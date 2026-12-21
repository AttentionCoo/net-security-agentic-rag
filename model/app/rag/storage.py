"""个人资料持久化。每个操作都显式限定匿名会话，原始文件不落盘。"""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path

import numpy as np

from app.rag.catalog import Source, Passage
from app.rag.data_loader import DocumentError, MAX_DOCUMENTS
from app.rag.embeddings import DIMENSION, INDEX_VERSION


class PrivateStore:
    def __init__(self, directory: Path):
        directory.mkdir(parents=True, exist_ok=True)
        self.path = directory / "knowledge.sqlite3"
        with self.connect() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS documents (
                owner TEXT NOT NULL, id TEXT NOT NULL, source TEXT NOT NULL,
                chunks TEXT NOT NULL, size INTEGER NOT NULL, vectors BLOB, version TEXT,
                PRIMARY KEY (owner, id))""")

    @contextmanager
    def connect(self):
        connection = sqlite3.connect(self.path, timeout=8)
        try:
            with connection:
                connection.execute("PRAGMA secure_delete = ON")
                yield connection
        finally:
            connection.close()

    def list(self, owner: str) -> list[tuple[Source, int]]:
        with self.connect() as db:
            rows = db.execute("SELECT source, size FROM documents WHERE owner=? ORDER BY rowid DESC",
                              (owner,)).fetchall()
        return [(Source(**json.loads(raw)), size) for raw, size in rows]

    def load(self, owner: str, doc_id: str | None = None):
        with self.connect() as db:
            rows = db.execute(
                "SELECT source, chunks, vectors, version FROM documents "
                "WHERE owner=? AND (? IS NULL OR id=?) ORDER BY rowid DESC",
                (owner, doc_id, doc_id),
            ).fetchall()
        for raw, text, matrix, version in rows:
            chunks = [Passage(**p) for p in json.loads(text)]
            vectors = None
            if version == INDEX_VERSION and matrix:
                vectors = np.frombuffer(matrix, dtype="<f4").reshape((len(chunks), DIMENSION))
            yield Source(**json.loads(raw)), chunks, vectors

    def save(self, owner: str, source: Source, chunks: list[Passage],
             vectors: np.ndarray | None) -> bool:
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            ids = {row[0] for row in db.execute("SELECT id FROM documents WHERE owner=?", (owner,))}
            if source.id in ids:
                return False
            if len(ids) >= MAX_DOCUMENTS:
                raise DocumentError(f"个人资料已达 {MAX_DOCUMENTS} 份，请先移除不用的文件。")
            db.execute(
                "INSERT INTO documents (owner,id,source,chunks,size,vectors,version) VALUES(?,?,?,?,?,?,?)",
                (owner, source.id, json.dumps(asdict(source), ensure_ascii=False),
                 json.dumps([asdict(p) for p in chunks], ensure_ascii=False), len(chunks),
                 vectors.astype("<f4").tobytes() if vectors is not None else None, INDEX_VERSION),
            )
        return True

    def remove(self, owner: str, doc_id: str) -> bool:
        with self.connect() as db:
            return db.execute("DELETE FROM documents WHERE owner=? AND id=?", (owner, doc_id)).rowcount == 1
