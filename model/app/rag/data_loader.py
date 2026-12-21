"""将用户提供的文本、Markdown 和可提取文字的 PDF 转成带定位信息的片段。"""

from __future__ import annotations

import hashlib
import io
import re
from pathlib import Path

from pypdf import PdfReader

from app.rag.catalog import Passage, Source

MAX_BYTES = 5 * 1024 * 1024
MAX_PAGES = 100
MAX_CHARS = 120_000
MAX_CHUNKS = 320
MAX_DOCUMENTS = 12


class DocumentError(ValueError):
    """可以原样展示给上传者的校验错误。"""


def file_source(filename: str, body: bytes) -> Source:
    name = filename.strip()
    if (not name or len(name) > 130 or re.search(r'[/\\:\x00-\x1f\u202a-\u202e]', name)
            or Path(name).suffix.lower() not in {".pdf", ".txt", ".md"}):
        raise DocumentError("请上传文件名有效的 PDF、TXT 或 Markdown 文件。")
    if not body or len(body) > MAX_BYTES:
        raise DocumentError("文件不能为空，且不能超过 5 MB。")
    digest = hashlib.sha256(body).hexdigest()
    return Source("local-" + digest[:24], name, "个人资料", "我的资料", (Path(name).stem,),
                  "", digest, private=True)


def pdf_pages(body: bytes):
    if not body.startswith(b"%PDF-"):
        raise DocumentError("文件内容与 PDF 扩展名不符。")
    try:
        reader = PdfReader(io.BytesIO(body))
        if reader.is_encrypted:
            raise DocumentError("暂不支持加密 PDF。请使用已解密的文本版文件。")
        if len(reader.pages) > MAX_PAGES:
            raise DocumentError("PDF 不能超过 100 页。请按章节拆分后上传。")
        for page_no, page in enumerate(reader.pages, 1):
            yield f"PDF 第 {page_no} 页", page.extract_text() or ""
    except DocumentError:
        raise
    except Exception as error:
        raise DocumentError("无法解析 PDF，请确认文件完整且包含可选择的文字。") from error


def text_parts(body: bytes, markdown: bool):
    try:
        text = body.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise DocumentError("文本需使用 UTF-8 编码。") from error
    if re.search(r"[\x00-\x08\x0b\x0e-\x1f]", text) or text.startswith("%PDF-"):
        raise DocumentError("文本中含有二进制内容，请检查文件类型。")
    heading, lines = "", []
    for line in text.splitlines():
        if markdown and (match := re.match(r"^#{1,6}\s+(.{1,120})$", line)):
            if lines:
                yield heading, "\n".join(lines)
            heading, lines = match.group(1), []
        else:
            lines.append(line)
    if lines:
        yield heading, "\n".join(lines)


def split_passages(text: str):
    # 先按段落和句子切分，超长无标点片段再按字符截断。
    for paragraph in re.split(r"\n\s*\n+", text):
        paragraph = " ".join(paragraph.split())
        while len(paragraph) > 480:
            boundary = max(paragraph.rfind(ch, 180, 480) for ch in ("。", "！", "？", ". ", "；", " "))
            end = boundary + 1 if boundary >= 0 else 480
            yield paragraph[:end].strip()
            paragraph = paragraph[end:].strip()
        if paragraph:
            yield paragraph


def parse_file(source: Source, body: bytes) -> list[Passage]:
    extension = Path(source.title).suffix.lower()
    parts = pdf_pages(body) if extension == ".pdf" else text_parts(body, extension == ".md")
    result, total = [], 0
    for heading, text in parts:
        total += len(text)
        if total > MAX_CHARS:
            raise DocumentError("提取的文字超过 12 万字符，请拆分后上传。")
        for block in split_passages(text):
            if len(result) >= MAX_CHUNKS:
                raise DocumentError("段落过多，请按章节拆分后上传。")
            locator = heading or f"第 {len(result) + 1} 段"
            result.append(Passage(source.id, locator, block, heading, block))
    if not result or not any(re.search(r"[\w\u4e00-\u9fff]", p.text) for p in result):
        raise DocumentError("未检测到可检索文字，扫描件请先进行 OCR 识别。")
    return result
