"""用本机回环 HTTP 服务模拟模型供应方。仅观察公开 API 的请求和回答。"""

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from app.main import create_app


@pytest.fixture
def provider(monkeypatch):
    received = []
    responses = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            received.append((self.path, payload))
            reply = responses.pop(0) if responses else {}
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(reply).encode())

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as provider:
        worker = Thread(target=provider.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        worker.start()
        monkeypatch.setenv("SEC_LLM_ENABLED", "1")
        monkeypatch.setenv("SEC_LLM_BASE_URL", f"http://127.0.0.1:{provider.server_port}/v1")
        monkeypatch.setenv("SEC_LLM_MODEL", "demo")
        monkeypatch.setenv("SEC_LLM_API_KEY", "")
        monkeypatch.setenv("SEC_VECTORS", "0")
        monkeypatch.setenv("SEC_ALLOWED_HOSTS", "testserver")
        monkeypatch.setenv("SEC_COOKIE_SECURE", "0")
        try:
            yield received, responses
        finally:
            provider.shutdown()
            worker.join()


@pytest.fixture
def client(provider):
    with TemporaryDirectory() as folder, TestClient(create_app(Path(folder))) as api:
        yield api


def test_personal_questions_never_reach_the_model_even_for_an_empty_library(client, provider):
    received, _ = provider
    empty = client.post("/api/ask", json={"scope": "personal", "question": "内部文档记录了什么？"})
    assert empty.json()["status"] == "insufficient"
    assert received == []
    doc = client.post("/api/knowledge", content="银杏计划采用双人复核。".encode(), headers={
        "Content-Type": "application/octet-stream", "X-File-Name": quote("内部规程.md"),
    }).json()["document"]
    for scope in ["personal", "all", doc["id"]]:
        answer = client.post("/api/ask", json={"scope": scope, "question": "银杏计划采用什么措施？"})
        assert answer.json()["mode"] == "local"
        assert "双人复核" in answer.json()["answer"]
        assert received == []


def test_per_request_local_choice_prevents_rewrite_and_generation(client, provider):
    requests, _ = provider
    assert client.get("/api/knowledge").json()["model_local"]
    for q in ["如何防止 SQL 注入？", "如何种植樱桃？"]:
        result = client.post("/api/ask", json={"question": q, "allow_model": False}).json()
        assert result["mode"] == "local"
    assert requests == []


def test_model_suggesting_a_different_topic_cannot_create_evidence(client, provider):
    requests, responses = provider
    responses.append({"choices": [{"message": {"content": '{"terms":"多因素认证 MFA 密码 认证因素"}'}}]})
    result = client.post("/api/ask", json={"question": "如何种植樱桃？"}).json()
    assert result["status"] == "insufficient"
    assert result["citations"] == []
    assert len(requests) == 1


def test_ollama_chat_uses_json_and_returns_cited_answer(provider, monkeypatch):
    requests, responses = provider
    base = os.environ["SEC_LLM_BASE_URL"].removesuffix("/v1")
    monkeypatch.setenv("SEC_LLM_BASE_URL", base + "/api")
    monkeypatch.setenv("SEC_LLM_MODEL", "qwen3:1.7b")
    supported = "多因素认证要求至少两类不同的认证因素，口令加 PIN 仍属于同一类因素。"
    responses.append({"message": {"content": json.dumps({"points": [{"id": 1, "text": supported}]})}})
    with TemporaryDirectory() as folder, TestClient(create_app(Path(folder))) as api:
        result = api.post("/api/ask", json={"question": "什么是多因素认证？"}).json()
    assert result["mode"] == "model"
    assert result["answer"] == supported + " [1]"
    assert len(requests) == 1
    path, body = requests[0]
    assert path == "/api/chat"
    assert body["think"] is False
    assert body["stream"] is False
    assert body["format"]["type"] == "object"
    assert body["model"] == "qwen3:1.7b"
    points = body["format"]["properties"]["points"]
    assert points["minItems"] == points["maxItems"] == 1


def test_ollama_must_cover_every_citation_and_in_order(provider, monkeypatch):
    requests, responses = provider
    monkeypatch.setenv("SEC_LLM_BASE_URL", os.environ["SEC_LLM_BASE_URL"].removesuffix("/v1") + "/api")
    responses.append({"message": {"content": '{"points":[{"id":1,"text":"查询结构由程序预先定义。"}]}'}})
    with TemporaryDirectory() as folder, TestClient(create_app(Path(folder))) as api:
        result = api.post("/api/ask", json={"question": "如何防止 SQL 注入？"}).json()
    assert result["mode"] == "fallback"
    count = len(result["citations"])
    assert count > 1
    points = requests[0][1]["format"]["properties"]["points"]
    assert points["minItems"] == points["maxItems"] == count


@pytest.mark.parametrize("text", [
    "这份材料讨论的是气温和降雨变化。",
    "多因素认证要在 99 天内完成。",
    "对于多因素认证不需要至少两类不同的认证因素。",
    "访问 https://example.org 获取更详细的资料。",
])
def test_unsubstantiated_or_misleading_synthesis_falls_back_to_local(client, provider, text):
    requests, responses = provider
    content = json.dumps({"points": [{"id": 1, "text": text}]})
    responses.append({"choices": [{"message": {"content": content}}]})
    result = client.post("/api/ask", json={"question": "什么是多因素认证？"}).json()
    assert requests[0][0] == "/v1/chat/completions"
    assert result["mode"] == "fallback"
    assert result["answer"] == result["citations"][0]["summary"] + " [1]"
    assert text not in result["answer"]
