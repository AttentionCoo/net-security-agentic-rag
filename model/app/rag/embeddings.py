"""本地 BGE 中文向量编码。只加载固定版本 ONNX 文件，推理不访问网络。"""

from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

from app.rag.catalog import KNOWLEDGE, corpus_fingerprint, load_public

WEIGHTS = "15b717c382bcb518ba457b93ea6850ede7f4f1cd8937454aa06972366cd19bcc"
VOCAB = "48cea5d44424912a6fd1ea647bf4fe50b55ab8b1e5879c3275f80e339e8fae26"
INDEX_VERSION = f"{WEIGHTS}:{VOCAB}:cls-256-v1"
INDEX_PATH = KNOWLEDGE / "vectors.npz"
DIMENSION = 512


def verified(name: str, expected: str) -> Path:
    path = KNOWLEDGE / "encoder" / name
    with path.open("rb") as file:
        if hashlib.file_digest(file, "sha256").hexdigest() != expected:
            raise ValueError(f"编码器文件 {name} 校验失败，请恢复对应版本")
    return path


class Encoder:
    def __init__(self):
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        self.session = ort.InferenceSession(
            str(verified("model_quantized.onnx", WEIGHTS)), sess_options=options,
            providers=["CPUExecutionProvider"],
        )
        self.tokenizer = Tokenizer.from_file(str(verified("tokenizer.json", VOCAB)))
        self.tokenizer.enable_padding(pad_id=0, pad_token="[PAD]")
        self.tokenizer.enable_truncation(max_length=256)

    def encode(self, texts: list[str]) -> np.ndarray:
        result = np.empty((len(texts), DIMENSION), dtype=np.float32)
        order = sorted(range(len(texts)), key=lambda i: len(texts[i]))
        for start in range(0, len(order), 8):
            rows = order[start:start + 8]
            batch = self.tokenizer.encode_batch([texts[i] for i in rows])
            inputs = {key: np.asarray([getattr(item, attr) for item in batch], dtype=np.int64)
                      for key, attr in (("input_ids", "ids"), ("attention_mask", "attention_mask"),
                                        ("token_type_ids", "type_ids"))}
            cls = self.session.run(["last_hidden_state"], inputs)[0][:, 0]
            result[rows] = cls / np.maximum(np.linalg.norm(cls, axis=1, keepdims=True), 1e-9)
        return result

    def query(self, text: str) -> np.ndarray:
        return self.encode(["为这个句子生成表示以用于检索相关文章：" + text])[0]

    def public_vectors(self, texts: list[str]) -> np.ndarray:
        # 只复用与当前文档内容、分块顺序、编码器版本完全一致的预计算结果。
        if INDEX_PATH.exists():
            with np.load(INDEX_PATH, allow_pickle=False) as data:
                matrix = data["vectors"]
                if (data["version"].item() == INDEX_VERSION and
                        data["fingerprint"].item() == corpus_fingerprint(texts) and
                        matrix.shape == (len(texts), DIMENSION) and np.isfinite(matrix).all()):
                    return matrix.astype(np.float32)
        return self.encode(texts)


if __name__ == "__main__":
    sources, passages = load_public()
    texts = [p.embedding_text(sources[p.doc]) for p in passages]
    vectors = Encoder().encode(texts)
    temporary = INDEX_PATH.with_suffix(".tmp.npz")
    np.savez_compressed(temporary, version=INDEX_VERSION, vectors=vectors.astype(np.float16),
                        fingerprint=corpus_fingerprint(texts))
    temporary.replace(INDEX_PATH)
    print(f"已生成 {len(texts)} 条 {DIMENSION} 维本地向量。")
