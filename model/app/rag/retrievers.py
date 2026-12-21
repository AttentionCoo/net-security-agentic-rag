"""关键词和本地向量混合检索，限定来源后再做候选排序。"""

from __future__ import annotations

import logging
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from rank_bm25 import BM25Okapi

from app.rag.articles import article_heading
from app.rag.bm25_tokenizer import important, normalize, tokenize
from app.rag.catalog import Passage, Source, load_public
from app.rag.data_loader import DocumentError, MAX_DOCUMENTS, file_source, parse_file
from app.rag.embeddings import Encoder
from app.rag.storage import PrivateStore


@dataclass(frozen=True, slots=True)
class Hit:
    passage: Passage
    source: Source
    score: float
    similarity: float
    matches: frozenset[str]
    keyword_hits: frozenset[str]


class SearchIndex:
    def __init__(self, sources: dict[str, Source], passages: list[Passage], vectors: np.ndarray | None):
        self.sources = sources
        self.passages = passages
        self.vectors = vectors
        # 将技术缩写挂到同一来源的各段，英文简称也可以命中中文导读。
        names = {
            key: source.title + " " + " ".join(
                term for term in source.aliases if term.isascii() and len(term) <= 16)
            for key, source in sources.items()
        }
        corpus = [tokenize(f"{names[p.doc]} {p.location} {p.keywords} {p.text}") for p in passages]
        self.terms = [frozenset(words) for words in corpus]
        self.focus = [frozenset(tokenize(p.keywords)) for p in passages]
        self.bm25 = BM25Okapi(corpus) if any(corpus) else None

    def search(self, query: str, vector: np.ndarray | None, allowed: set[str], article: str,
               identifiers: tuple[str, ...], expansion: str = "") -> list[Hit]:
        terms = important(query)
        rank_terms = terms | important(expansion) if expansion else terms
        lexical = self.bm25.get_scores(sorted(rank_terms)) if self.bm25 else np.zeros(len(self.passages))
        dense = (np.einsum("ij,j->i", self.vectors, vector) if vector is not None and self.vectors is not None
                 else np.zeros(len(self.passages)))
        hits = []
        for i, p in enumerate(self.passages):
            if p.doc not in allowed:
                continue
            # 明确指定的条号、公告编号不能靠相近的向量替代。
            if article and article_heading(p.location, p.text) != article:
                continue
            if identifiers:
                literal = normalize(f"{self.sources[p.doc].title} {p.location} {p.excerpt}")
                if not all(re.search(r"(?<![a-z0-9-])" + re.escape(code) + r"(?![a-z0-9-])", literal)
                           for code in identifiers):
                    continue
            matches = terms & self.terms[i]
            focused = terms & self.focus[i]
            similarity = float(dense[i])
            if not matches and similarity < 0.4 and not (article or identifiers):
                continue
            # 各分量分别归一化。关键词命中仅提供有限加权，避免长片段支配排名。
            bm25 = max(float(lexical[i]), 0)
            coverage = len(matches) / max(len(terms), 1)
            # 单份资料中常见词的 BM25 逆文档频率可能为负。短索引用命中比例
            # 补足这部分权重，避免公共库中几个通用词盖过个人资料的完整主题。
            keyword_score = bm25 / (bm25 + 8)
            if len(self.passages) < 3:
                keyword_score = max(keyword_score, coverage)
            score = (0.50 * similarity + 0.16 * keyword_score
                     + 0.20 * coverage
                     + 0.085 * min(len(focused), 2))
            hits.append(Hit(p, self.sources[p.doc], score, similarity, matches, focused))
        return hits


@dataclass
class SearchView:
    """一次问答的可见来源快照。改写查询时也不能越过用户选择的边界。"""

    sources: dict[str, Source]
    indexes: list[SearchIndex]
    encoder: Encoder | None

    def search(self, query: str, preferred: str = "", article: str = "",
               identifiers: tuple[str, ...] = (), limit: int = 10, expansion: str = "") -> list[Hit]:
        allowed = set(self.sources)
        if article:
            # 同号条款不能跨文件替换。未确定文件时要求用户先澄清。
            allowed.intersection_update({preferred})
        elif preferred:
            # 自有规程与公共指南均可能适用；其他公共主题交给各自的子问题。
            allowed = {key for key in allowed if key == preferred or self.sources[key].private}
        if not allowed:
            return []
        vector = self.encoder.query(query) if self.encoder else None
        hits = []
        for index in self.indexes:
            if allowed.intersection(index.sources):
                hits.extend(index.search(query, vector, allowed, article, identifiers, expansion))
        return sorted(hits, key=lambda hit: hit.score, reverse=True)[:limit]


class KnowledgeBase:
    def __init__(self, data_dir: Path, use_vectors: bool = True):
        self.storage = PrivateStore(data_dir)
        sources, passages = load_public()
        self.counts = Counter(p.doc for p in passages)
        self.encoder = None
        vectors = None
        if use_vectors:
            try:
                self.encoder = Encoder()
                vectors = self.encoder.public_vectors([p.embedding_text(sources[p.doc]) for p in passages])
            except (OSError, ValueError, RuntimeError) as exc:
                logging.warning("向量服务不可用，降级为关键词检索（%s）", type(exc).__name__)
                self.encoder = None
        self.public = SearchIndex(sources, passages, vectors)

    @property
    def retrieval(self) -> str:
        return "hybrid" if self.encoder else "bm25"

    def documents(self, owner: str) -> list[dict]:
        items = [doc.public(size) for doc, size in self.storage.list(owner)]
        return items + [doc.public(self.counts[doc.id]) for doc in self.public.sources.values()]

    def detail(self, owner: str, doc_id: str) -> dict:
        if doc_id in self.public.sources:
            doc = self.public.sources[doc_id]
            parts = [p for p in self.public.passages if p.doc == doc_id]
        else:
            found = next(self.storage.load(owner, doc_id), None)
            if not found:
                raise KeyError(doc_id)
            doc, parts, _ = found
        return {**doc.public(len(parts)), "passages": [
            {"location": p.location, "text": p.text, "excerpt": p.excerpt} for p in parts]}

    def ingest(self, owner: str, filename: str, body: bytes) -> dict:
        doc = file_source(filename, body)
        existing = self.storage.list(owner)
        for saved, count in existing:
            if saved.id == doc.id:
                return {"created": False, "document": saved.public(count)}
        if len(existing) >= MAX_DOCUMENTS:
            raise DocumentError(f"个人资料已达 {MAX_DOCUMENTS} 份，请先移除不用的文件。")
        passages = parse_file(doc, body)
        vectors = self.encoder.encode([p.embedding_text(doc) for p in passages]) if self.encoder else None
        created = self.storage.save(owner, doc, passages, vectors)
        actual = doc.public(len(passages)) if created else next(
            item.public(size) for item, size in self.storage.list(owner) if item.id == doc.id)
        return {"created": created, "document": actual}

    def view(self, owner: str, scope: str) -> SearchView:
        sources, indexes = {}, []
        if scope in {"all", "public"} or scope in self.public.sources:
            indexes.append(self.public)
            if scope in self.public.sources:
                sources[scope] = self.public.sources[scope]
            else:
                sources.update(self.public.sources)
        if scope in {"all", "personal"} or scope.startswith("local-"):
            selected = scope if scope.startswith("local-") else None
            docs, parts, matrices = {}, [], []
            for doc, passages, vectors in self.storage.load(owner, selected):
                docs[doc.id] = doc
                parts.extend(passages)
                if self.encoder:
                    if vectors is None:
                        vectors = self.encoder.encode([p.embedding_text(doc) for p in passages])
                    matrices.append(vectors)
            if parts:
                sources.update(docs)
                indexes.append(SearchIndex(docs, parts, np.vstack(matrices) if matrices else None))
        if not sources and scope != "personal":
            raise KeyError(scope)
        return SearchView(sources, indexes, self.encoder)
