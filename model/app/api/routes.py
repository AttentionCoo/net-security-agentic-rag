"""知识库管理与问答接口。流式和普通请求共享同一条检索图。"""

import json
import logging
from threading import BoundedSemaphore
from urllib.parse import unquote

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from starlette.concurrency import run_in_threadpool

from app.agents.security_graph import events
from app.rag.data_loader import DocumentError, MAX_BYTES, MAX_DOCUMENTS

router = APIRouter(prefix="/api")
uploads = BoundedSemaphore(2)
queries = BoundedSemaphore(6)


class Question(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    question: str = Field(min_length=1, max_length=1500)
    scope: str = Field(default="all", pattern=r"^[a-z0-9-]{1,64}$")
    previous_question: str = Field(default="", max_length=1500)
    allow_model: StrictBool = True


@router.get("/knowledge")
def documents(request: Request):
    kb = request.app.state.kb
    items = kb.documents(request.state.owner)
    generator = request.app.state.generator
    return {"documents": items, "count": len(items), "chunks": sum(d["count"] for d in items),
            "retrieval": kb.retrieval, "model_enabled": generator is not None,
            "model_local": bool(generator and generator.local),
            "max_bytes": MAX_BYTES, "max_documents": MAX_DOCUMENTS}


@router.get("/knowledge/{doc_id}")
def document(doc_id: str, request: Request):
    try:
        return request.app.state.kb.detail(request.state.owner, doc_id)
    except KeyError:
        raise HTTPException(404, "资料不存在或已被移除。") from None


@router.post("/knowledge")
async def upload(request: Request):
    if request.headers.get("content-type", "").split(";")[0].lower() != "application/octet-stream":
        raise HTTPException(415, "请发送二进制文件内容并指定 X-File-Name。")
    if not uploads.acquire(blocking=False):
        raise HTTPException(429, "正在处理其他文件，请稍后再试。")
    try:
        filename = unquote(request.headers.get("x-file-name", ""), errors="strict")
        body = await request.body()
        return await run_in_threadpool(request.app.state.kb.ingest, request.state.owner, filename, body)
    except UnicodeDecodeError:
        raise HTTPException(400, "文件名编码错误。") from None
    except DocumentError as exc:
        raise HTTPException(400, str(exc)) from None
    finally:
        uploads.release()


@router.delete("/knowledge/{doc_id}")
def remove(doc_id: str, request: Request):
    kb = request.app.state.kb
    if doc_id in kb.public.sources:
        raise HTTPException(403, "内置资料为只读。")
    if not kb.storage.remove(request.state.owner, doc_id):
        raise HTTPException(404, "资料不存在或已被移除。")
    return {"deleted": doc_id}


def _prepare(request: Request, payload: Question):
    try:
        view = request.app.state.kb.view(request.state.owner, payload.scope)
    except KeyError:
        raise HTTPException(404, "所选资料已不可用，请选择其他范围。") from None
    generator = request.app.state.generator if payload.allow_model else None
    return events(view, payload.question, payload.previous_question, generator)


@router.post("/ask")
def ask(payload: Question, request: Request):
    if not queries.acquire(blocking=False):
        raise HTTPException(429, "并发提问较多，请稍后重试。")
    try:
        return next(event["data"] for event in _prepare(request, payload) if event["type"] == "result")
    finally:
        queries.release()


@router.post("/ask/stream")
def stream(payload: Question, request: Request):
    generated = _prepare(request, payload)

    def lines():
        if not queries.acquire(blocking=False):
            yield 'event: error\ndata: {"detail":"并发提问较多，请稍后重试。"}\n\n'
            return
        try:
            for item in generated:
                data = json.dumps(item["data"], ensure_ascii=False, separators=(",", ":"))
                yield f"event: {item['type']}\ndata: {data}\n\n"
        except Exception as exc:
            logging.error("问答流未完成（%s）", type(exc).__name__)
            yield 'event: error\ndata: {"detail":"回答生成中断，请重新提问。"}\n\n'
        finally:
            generated.close()
            queries.release()

    return StreamingResponse(lines(), media_type="text/event-stream",
                             headers={"X-Accel-Buffering": "no", "Cache-Control": "no-store"})
