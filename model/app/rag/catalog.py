"""知识来源、原文片段与引用，内置资料只从明确的清单读取。"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
KNOWLEDGE = ROOT / "knowledge"


@dataclass(frozen=True, slots=True)
class Source:
    id: str
    title: str
    category: str
    publisher: str
    aliases: tuple[str, ...]
    url: str
    sha256: str
    private: bool = False

    def public(self, count: int) -> dict:
        data = asdict(self)
        data["tags"] = data.pop("aliases")
        return {**data, "count": count}


@dataclass(frozen=True, slots=True)
class Passage:
    doc: str
    location: str
    text: str
    keywords: str
    excerpt: str

    def embedding_text(self, source: Source) -> str:
        # 正文放在关键词前，避免长词表截断正文。英文指南同时保留原章节名。
        return f"{source.title} {self.text} {self.keywords} {self.location}"

    def citation(self, source: Source, number: int) -> dict:
        url = source.url
        if self.location.startswith("PDF 第 ") and url:
            url += "#page=" + self.location.split()[2]
        return {
            "number": number, "doc_id": source.id, "title": source.title,
            "publisher": source.publisher, "url": url, "location": self.location,
            "excerpt": self.excerpt, "summary": self.text, "private": source.private,
            "sha256": source.sha256,
        }


def public_sources() -> dict[str, Source]:
    docs = json.loads((KNOWLEDGE / "sources.json").read_text("utf-8"))
    sources = {
        doc["id"]: Source(**{k: doc[k] for k in ("id", "title", "category", "publisher", "url", "sha256")},
                          aliases=tuple(doc["aliases"]))
        for doc in docs
    }
    if len(sources) != len(docs):
        raise RuntimeError("知识库来源清单包含重复编号。")
    return sources


def load_public() -> tuple[dict[str, Source], list[Passage]]:
    sources = public_sources()
    passages = [Passage(**json.loads(line)) for line in
                (KNOWLEDGE / "corpus.jsonl").read_text("utf-8").splitlines() if line.strip()]
    if not passages or set(sources) != {p.doc for p in passages}:
        raise RuntimeError("知识库来源清单与证据不匹配，请重新编译知识库。")
    return sources, passages


def corpus_fingerprint(texts: list[str]) -> str:
    return hashlib.sha256(json.dumps(texts, ensure_ascii=False).encode()).hexdigest()
