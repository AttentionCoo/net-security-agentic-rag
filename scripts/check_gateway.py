"""在独立临时目录启动知识服务与 Java 网关，验证问答、引用、会话和导入。"""

from __future__ import annotations

import json
import os
from pathlib import Path
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic, sleep
from urllib.parse import quote

import httpx
import uvicorn

ROOT = Path(__file__).resolve().parents[1]
JAR = ROOT / "backend/security-server/target/security-server-1.0.0.jar"


def local_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def wait_ready(client: httpx.Client, process: subprocess.Popen | None = None) -> dict:
    deadline = monotonic() + 50
    while monotonic() < deadline:
        if process is not None and process.poll() is not None:
            raise RuntimeError("测试服务启动时退出，请检查上面的启动日志。")
        try:
            response = client.get("/api/health", timeout=2)
            if response.status_code == 200 and response.json().get("status") == "ready":
                return response.json()
        except httpx.TransportError:
            pass
        sleep(0.3)
    raise TimeoutError("等待服务就绪超时。")


def verify(client: httpx.Client):
    origin = str(client.base_url).rstrip("/")
    client.headers["Origin"] = origin
    catalog = client.get("/api/knowledge").raise_for_status().json()
    assert catalog["count"] and not catalog["model_enabled"]
    assert client.cookies.get("seckb_session")
    response = client.post("/api/ask", json={"question": "什么是 Agentic RAG？"}).raise_for_status()
    ref = response.json()["citations"][0]
    assert ref["doc_id"] == "langchain-retrieval"
    source = client.get("/api/knowledge/" + ref["doc_id"]).raise_for_status().json()
    assert source["sha256"] == ref["sha256"]
    item = client.post("/api/knowledge", headers={
        "Content-Type": "application/octet-stream", "X-File-Name": quote("样例制度.md"),
    }, content="# 变更管理\n银杏计划要求重要资料的变更由两名管理员共同复核。".encode()).raise_for_status().json()
    doc_id = item["document"]["id"]
    path = "/api/knowledge/" + doc_id
    assert item["created"] and item["document"]["title"] == "样例制度.md"
    try:
        with httpx.Client(base_url=origin, trust_env=False) as other:
            assert other.get(path).status_code == 404
        payload = {"question": "银杏计划的重要资料如何变更？", "scope": doc_id}
        with client.stream("POST", "/api/ask/stream", json=payload) as stream:
            stream.raise_for_status()
            assert stream.headers["content-type"].startswith("text/event-stream")
            assert stream.headers["x-accel-buffering"] == "no"
            events = [json.loads(line[6:]) for line in stream.iter_lines() if line.startswith("data: ")]
        *progress, result = events
        assert progress == result["trace"]
        assert result["mode"] == "local" and "两名管理员" in result["answer"]
        assert result["citations"][0]["doc_id"] == doc_id
    finally:
        client.delete(path).raise_for_status()
    assert client.get(path).status_code == 404
    assert client.get("/api/knowledge").json()["count"] == catalog["count"]
    print("已通过网关验证目录、原文定位、Markdown 导入、会话隔离、流式回答和删除。")


def main():
    if not JAR.is_file():
        raise SystemExit("请先运行 mvn -B -f backend/security-server/pom.xml package")
    sys.path.insert(0, str(ROOT / "model"))
    os.environ.update(SEC_COOKIE_SECURE="0", SEC_LLM_ENABLED="false", SEC_ALLOWED_HOSTS="127.0.0.1", SEC_VECTORS="1")
    from app.main import create_app

    with TemporaryDirectory() as directory:
        port = local_port()
        service_url = f"http://127.0.0.1:{port}"
        server = uvicorn.Server(uvicorn.Config(create_app(Path(directory)), host="127.0.0.1",
                                               port=port, access_log=False, log_level="warning"))
        worker = Thread(target=server.run, daemon=True)
        worker.start()
        gateway = None
        try:
            with httpx.Client(base_url=service_url, trust_env=False) as client:
                status = wait_ready(client)
                assert status["retrieval"] == "hybrid" and status["chunks"] > 0
            gateway_port = local_port()
            env = dict(os.environ, SEC_GATEWAY_HOST="127.0.0.1", SEC_GATEWAY_PORT=str(gateway_port),
                       SEC_SERVICE_URL=service_url)
            gateway = subprocess.Popen(["java", "-jar", str(JAR)], cwd=ROOT, env=env)
            with httpx.Client(base_url=f"http://127.0.0.1:{gateway_port}", timeout=12, trust_env=False) as client:
                assert wait_ready(client, gateway) == status
                verify(client)
        finally:
            server.should_exit = True
            if gateway is not None and gateway.poll() is None:
                gateway.terminate()
                try:
                    gateway.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    gateway.kill()
                    gateway.wait()
            worker.join(timeout=10)


if __name__ == "__main__":
    main()
