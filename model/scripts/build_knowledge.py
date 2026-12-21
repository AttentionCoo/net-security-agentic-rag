"""校验官方快照，将带来源的防护要点和法规条款编译为离线知识库。"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import tempfile
import urllib.request
from pathlib import Path

from pypdf import PdfReader

ROOT = Path(__file__).resolve().parents[1] / "knowledge"
RAW = ROOT / "raw"


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def fetch(url: str, path: Path, checksum: str) -> None:
    """只下载清单里的 HTTPS 资源。网络错误或上游变化不覆盖现有文件。"""
    if not url.startswith("https://"):
        raise ValueError("只允许 HTTPS 来源")
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and digest(path) == checksum:
        return
    with tempfile.TemporaryDirectory(dir=path.parent) as directory:
        staged = Path(directory) / "source"
        curl = shutil.which("curl")
        if curl:
            subprocess.run(
                [curl, "--proto", "=https", "-fsSL", "--retry", "3", "--retry-all-errors",
                 "--connect-timeout", "15", "--max-time", "300", "-o", str(staged), url],
                check=True,
            )
        else:
            with urllib.request.urlopen(url, timeout=90) as response, staged.open("wb") as out:
                shutil.copyfileobj(response, out)
        if digest(staged) != checksum:
            raise ValueError(f"{url} 内容已变化，请人工复核新版本后更新清单与摘录")
        os.replace(staged, path)


def clean(text: str) -> str:
    return " ".join(text.replace("\u200b", "").split())


def plaintext(markup: str) -> str:
    return clean(html.unescape(re.sub(r"<[^>]+>", " ", markup)))


def article_units(source: str, count: int) -> list[tuple[str, str]]:
    """按法律条号保留完整上下文，不能将一个适用条件和它的例外拆开。"""
    paragraphs = re.findall(r"<p(?:\s[^>]*)?>(.*?)</p\s*>", source, re.I | re.S)
    articles = {}
    current = None
    for paragraph in paragraphs:
        line = clean(html.unescape(re.sub(r"<[^>]+>", "", paragraph)))
        match = re.match(r"^第[一二三四五六七八九十百零]+条", line)
        if match:
            current = match.group()
            articles[current] = [line]
            if len(articles) == count:
                break
        elif current and line and not re.match(r"^第[一二三四五六七八九十百]+[章节]", line):
            articles[current].append(line)
    if len(articles) != count or not articles[current][0].endswith("施行。"):
        raise ValueError(f"法规条数或终止标记异常，共 {len(articles)} 条")
    return [(key, "\n".join(lines)) for key, lines in articles.items()]


def sections(path: Path) -> list[tuple[str, str]]:
    """记录 PDF 物理页或网页和 Markdown 的小节名，避免跨章节引用。"""
    if path.suffix == ".pdf":
        return [(f"PDF 第 {n} 页", clean(page.extract_text()))
                for n, page in enumerate(PdfReader(path).pages, start=1)]
    text = path.read_text("utf-8")
    if path.suffix == ".md":
        text = re.sub(r"(?ms)^\s*\x60\x60\x60.*?^\s*\x60\x60\x60[^\n]*", "", text)
        text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
        text = re.sub(r"[*\x60]", "", text)
        parts = re.split(r"(?m)^#{1,6}\s+(.+)$", text)
        return [(clean(a), clean(b)) for a, b in zip(parts[1::2], parts[2::2])]
    text = re.sub(r"(?is)<(script|style|nav|footer)\b.*?</\1>", "", text)
    parts = re.split(r"(?is)<h[1-4]\b[^>]*>(.*?)</h[1-4]>", text)
    return [(plaintext(a), plaintext(b)) for a, b in zip(parts[1::2], parts[2::2])]


def excerpt(parts: list[tuple[str, str]], anchor: str, *, excerpt_only: bool = False) -> tuple[str, str]:
    # 摘录必须命中下载的原文，不能由模型臆造引文。可指定页码或标题片段以消歧。
    scope, _, needle = anchor.rpartition("::")
    for heading, text in parts:
        if scope.casefold() not in heading.casefold():
            continue
        start = text.lower().find(needle.lower())
        if start < 0:
            continue
        if excerpt_only:
            return heading, text[start:start + len(needle)]
        left = max(0, start - 160)
        marker = text.rfind(". ", left, start)
        if marker != -1:
            left = marker + 2
        elif left:
            left = text.find(" ", left, start) + 1 or left
        right = text.find(". ", start + len(needle) + 100, start + 420)
        if right == -1:
            right = text.rfind(" ", start + len(needle), start + 390) if len(text) > start + 390 else len(text)
        if right <= start:
            right = len(text)
        return heading, text[left:right + 1].strip()
    raise LookupError(anchor)


def read_notes() -> dict:
    notes = {}
    for file in sorted((ROOT / "notes").glob("*.txt")):
        for line_no, line in enumerate(file.read_text("utf-8").splitlines(), 1):
            if not line or line.startswith("#"):
                continue
            record = [v.strip() for v in line.split("|")]
            if len(record) != 4 or not all(record):
                raise ValueError(f"{file.name}:{line_no} 格式异常")
            doc_id, terms, anchor, summary = record
            notes.setdefault(doc_id, []).append((terms, anchor, summary))
    return notes


def build(download: bool) -> None:
    sources = json.loads((ROOT / "sources.json").read_text("utf-8"))
    notes = read_notes()
    chunks, errors = [], []
    for source in sources:
        doc_id = source["id"]
        path = RAW / source["filename"]
        if download:
            fetch(source["download"], path, source["sha256"])
        if not path.is_file() or digest(path) != source["sha256"]:
            raise ValueError(f"{path.name} 缺失或校验失败。可运行 --download 恢复固定版本")
        entries = notes.pop(doc_id, [])
        if not entries:
            errors.append(f"{doc_id} 缺少中文要点")
        if count := source.get("article_count"):
            articles = article_units(path.read_text("utf-8"), count)
            lookup = {locator: (terms, summary) for terms, locator, summary in entries}
            if len(lookup) != len(entries) or lookup.keys() - dict(articles).keys():
                errors.append(f"{doc_id} 存在重复或缺失条号")
            for locator, quote in articles:
                terms, summary = lookup.get(locator, ("", quote))
                chunks.append(dict(doc=doc_id, location=locator, text=summary, keywords=terms, excerpt=quote))
        elif entries:
            parts = sections(path)
            for terms, anchor, summary in entries:
                try:
                    locator, quote = excerpt(parts, anchor, excerpt_only=source.get("excerpt_only", False))
                except LookupError:
                    errors.append(f"{doc_id} 未匹配原文：{anchor}")
                    continue
                chunks.append(dict(doc=doc_id, location=locator, text=summary, keywords=terms, excerpt=quote))
    if errors or notes:
        raise ValueError("\n".join(errors + [f"未知来源 {doc}" for doc in notes]))
    result = "".join(json.dumps(chunk, ensure_ascii=False) + "\n" for chunk in chunks)
    temp = ROOT / "corpus.jsonl.tmp"
    temp.write_bytes(result.encode())
    temp.replace(ROOT / "corpus.jsonl")
    print(f"已核对 {len(sources)} 份原文，生成 {len(chunks)} 条可定位证据。")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download", action="store_true", help="从固定官方地址补齐缺失的快照")
    build(parser.parse_args().download)
