"""安全知识库入口。可直接托管 Vue 产物，也可作为 Spring 网关后的独立服务。"""

from __future__ import annotations

import hashlib
import os
import re
import secrets
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

import uvicorn
from dotenv import dotenv_values
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.agents.generator import Generator
from app.api.routes import router
from app.rag.catalog import ROOT
from app.rag.data_loader import MAX_BYTES
from app.rag.retrievers import KnowledgeBase

# 只加载本项目的配置。进程环境优先，兼容已有工作区里的其他应用配置。
for env_file in (ROOT.parent / ".env", ROOT / ".env"):
    for name, value in dotenv_values(env_file, interpolate=False).items():
        if name.startswith("SEC_") and value is not None:
            os.environ.setdefault(name, value)
COOKIE = "seckb_session"


class LimitRequestSize:
    """读取请求流时计数，分块编码和未发送 Content-Length 的请求也受限。"""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] not in {"POST", "PATCH", "PUT"}:
            return await self.app(scope, receive, send)
        limit = MAX_BYTES if scope["path"] == "/api/knowledge" else 24 * 1024
        error = JSONResponse({"detail": "请求内容过大，上传文件不能超过 5 MB。"}, status_code=413)
        length = dict(scope["headers"]).get(b"content-length", b"0")
        if not length.isdigit() or len(length) > 9 or int(length) > limit:
            return await error(scope, receive, send)
        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            body.extend(message.get("body", b""))
            if len(body) > limit:
                return await error(scope, receive, send)
            if not message.get("more_body"):
                break
        consumed = False

        async def replay():
            nonlocal consumed
            if consumed:
                return await receive()
            consumed = True
            return {"type": "http.request", "body": bytes(body), "more_body": False}

        await self.app(scope, replay, send)


def create_app(data_dir: Path | None = None, dist: Path | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        folder = data_dir or Path(os.getenv("SEC_DATA_DIR") or ROOT / "var")
        app.state.kb = KnowledgeBase(folder, os.getenv("SEC_VECTORS", "1").lower() not in {"0", "false"})
        app.state.generator = Generator.configured()
        yield

    application = FastAPI(title="安知 · 网络安全知识库", version="1.0.0",
                          docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    application.add_middleware(LimitRequestSize)

    @application.middleware("http")
    async def browser_scope(request: Request, call_next):
        path = request.url.path
        if not path.startswith("/api/") or path == "/api/health":
            return await call_next(request)
        origin = request.headers.get("origin")
        if (request.headers.get("sec-fetch-site") == "cross-site"
                or origin and urlsplit(origin).netloc.lower() != request.headers.get("host", "").lower()):
            return JSONResponse({"detail": "请从本站发起请求。"}, status_code=403)
        sid = request.cookies.get(COOKIE, "")
        fresh = not re.fullmatch("[a-zA-Z0-9_-]{43}", sid)
        if fresh:
            sid = secrets.token_urlsafe(32)
        request.state.owner = hashlib.sha256(sid.encode()).hexdigest()
        response = await call_next(request)
        if fresh:
            response.set_cookie(COOKIE, sid, httponly=True, samesite="strict",
                                secure=request.url.scheme == "https" or os.getenv("SEC_COOKIE_SECURE") == "1",
                                max_age=365 * 24 * 3600, path="/api")
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    hosts = os.getenv("SEC_ALLOWED_HOSTS", "localhost,127.0.0.1,model,backend,testserver").split(",")
    application.add_middleware(TrustedHostMiddleware, allowed_hosts=[host.strip() for host in hosts if host.strip()])

    @application.exception_handler(RequestValidationError)
    async def invalid_request(_request, _error):
        return JSONResponse({"detail": "请检查问题与资料范围。问题须为 1 至 1500 个字符。"}, status_code=422)

    @application.get("/api/health")
    @application.get("/health")
    def health():
        kb = application.state.kb
        return {"status": "ready", "documents": len(kb.public.sources), "chunks": len(kb.public.passages),
                "retrieval": kb.retrieval, "model_enabled": application.state.generator is not None}

    application.include_router(router)
    static = dist or Path(os.getenv("SEC_STATIC_DIR") or ROOT.parent / "frontend" / "dist")
    if (static / "index.html").is_file():
        application.mount("/", StaticFiles(directory=static, html=True), name="frontend")
    return application


app = create_app()

if __name__ == "__main__":
    default_port = os.getenv("SEC_WEB_PORT", "8088") if "--web" in sys.argv else "8000"
    uvicorn.run(app, host=os.getenv("SEC_HOST", "127.0.0.1"), port=int(os.getenv("SEC_PORT", default_port)),
                access_log=False, proxy_headers=False)
