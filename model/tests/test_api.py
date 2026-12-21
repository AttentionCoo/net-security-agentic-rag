"""普通回答与流式回答应具有一致的依据和边界行为。"""

import json

import pytest


def test_catalog_has_search_aliases_and_sources(api):
    health = api.get("/api/health").json()
    catalog = api.get("/api/knowledge").json()
    assert health["documents"] == catalog["count"] == len(catalog["documents"])
    assert health["chunks"] == sum(doc["count"] for doc in catalog["documents"])
    assert health["retrieval"] in {"hybrid", "bm25"}
    assert not health["model_enabled"]
    assert any("mfa" in [tag.lower() for tag in doc["tags"]] for doc in catalog["documents"])


@pytest.mark.parametrize("question,status,rounds", [
    ("网络安全法第23条", "answered", 1),
    ("网络安全法第23条和第99条", "partial", 1),
    ("如何种植樱桃？", "insufficient", 2),
])
def test_stream_matches_ordinary_response_and_traces(api, question, status, rounds):
    body = {"question": question, "scope": "public", "allow_model": False}
    response = api.post("/api/ask/stream", json=body)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    frames = response.text.strip().split("\n\n")
    assert all(f.startswith("event: progress\n") for f in frames[:-1])
    assert frames[-1].startswith("event: result\n")
    *steps, answer = [json.loads(f.split("data: ", 1)[1]) for f in frames]
    assert answer["trace"] == steps
    assert answer["status"] == status and answer["rounds"] == rounds
    stages = [s["stage"] for s in steps]
    assert stages.count("retrieve") == stages.count("judge") == rounds
    assert stages.count("rewrite") == rounds - 1
    assert stages[-2:] == ["compose", "answer"]
    ordinary = api.post("/api/ask", json=body).json()
    assert all(answer[key] == ordinary[key] for key in ordinary if key != "elapsed_ms")
    for ref in answer["citations"]:
        doc = api.get("/api/knowledge/" + ref["doc_id"]).json()
        assert ref["sha256"] == doc["sha256"]
        assert {"text": ref["summary"], "location": ref["location"], "excerpt": ref["excerpt"]} in doc["passages"]


@pytest.mark.parametrize("path", ["/api/ask", "/api/ask/stream"])
def test_invalid_requests_and_missing_documents(api, path):
    for question in ["", "  ", "字" * 1501]:
        assert api.post(path, json={"question": question}).status_code == 422
    assert api.post(path, json={"question": "本文件要求什么？", "scope": "local-missing"}).status_code == 404
    assert api.post(path, json={"question": "规定", "allow_model": "yes"}).status_code == 422
