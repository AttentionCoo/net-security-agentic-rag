"""验证文件导入、资料范围、跨会话隔离及来源定位。"""

import io
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter


def upload(client, name, content):
    if isinstance(content, str):
        content = content.encode()
    return client.post("/api/knowledge", headers={
        "X-File-Name": quote(name), "Content-Type": "application/octet-stream",
    }, content=content)


def test_markdown_artifacts_are_owner_scoped_and_idempotent(api):
    before = api.get("/api/knowledge").json()
    body = "# 复核规程\n银杏计划的重要资料变更必须双人复核。参考内部编号 [12]。"
    item = upload(api, "组织要求.md", body).json()
    assert item["created"]
    doc = item["document"]
    path = "/api/knowledge/" + doc["id"]
    assert doc["private"] and doc["count"] == 1
    try:
        duplicate = upload(api, "重复副本.md", body).json()
        assert not duplicate["created"] and duplicate["document"] == doc
        assert api.get("/api/knowledge").json()["count"] == before["count"] + 1
        assert api.get(path).json()["passages"][0]["location"] == "复核规程"
        payload = {"scope": doc["id"], "question": "银杏计划的重要资料变更要求是什么？"}
        answer = api.post("/api/ask", json=payload).json()
        assert answer["status"] == "answered"
        assert answer["citations"][0]["private"]
        assert "［12］" in answer["answer"] and "[12]" not in answer["answer"]
        assert "[12]" in answer["citations"][0]["excerpt"]
        public = api.post("/api/ask", json={**payload, "scope": "public"}).json()
        assert "双人复核" not in public["answer"]
        with TestClient(api.app, base_url="http://testserver") as other:
            assert other.get(path).status_code == 404
            assert other.post("/api/ask", json=payload).status_code == 404
            assert other.delete(path).status_code == 404
            assert other.get("/api/knowledge").json()["count"] == before["count"]
        assert api.get(path).status_code == 200
    finally:
        assert api.delete(path).status_code == 200
    assert api.get(path).status_code == 404
    assert api.post("/api/ask", json=payload).status_code == 404


def test_private_article_does_not_return_a_cross_reference_or_another_number(api):
    text = "# 第11条\n月桂例会只讨论复核通知，参照第十二条。\n\n# 第12条\n月桂资料归档由两名复核员共同签署。"
    doc = upload(api, "月桂管理规范.md", text).json()["document"]
    try:
        result = api.post("/api/ask", json={"scope": doc["id"], "question": "第12条是什么？"}).json()
        assert "共同签署" in result["answer"]
        assert result["citations"][0]["location"] == "第12条"
    finally:
        api.delete("/api/knowledge/" + doc["id"])


@pytest.mark.parametrize("name,body", [
    ("文档.md", ""), ("无效.pdf", "这是文本"), ("记录.txt", b"\xff"),
    ("空文件.txt", "   "), ("文件.docx", "无效"), ("目录/文件.txt", "无效"),
    pytest.param("内容.md", "a" * 120_001, id="too-many-characters"),
])
def test_rejected_files_are_not_saved(api, name, body):
    assert upload(api, name, body).status_code == 400


def test_scanned_pdf_requires_ocr(api):
    buffer = io.BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    writer.write(buffer)
    result = upload(api, "空白页.pdf", buffer.getvalue())
    assert result.status_code == 400 and "OCR" in result.json()["detail"]


def test_file_size_type_and_read_only_documents(api):
    assert api.post("/api/knowledge", json={"file": "text"}).status_code == 415
    assert upload(api, "超限.txt", b"x" * (5 * 1024 * 1024 + 1)).status_code == 413
    assert api.delete("/api/knowledge/owasp-rag").status_code == 403
    assert api.get("/api/knowledge/owasp-rag").status_code == 200
