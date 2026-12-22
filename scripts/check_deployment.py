"""通过网页入口验证已部署的静态资源、知识目录、问答与 SSE，无需第三方依赖。"""

from __future__ import annotations

import argparse
from http.cookiejar import CookieJar
import json
import re
from urllib.error import URLError
from urllib.request import HTTPCookieProcessor, ProxyHandler, Request, build_opener


def check(base_url: str):
    base_url = base_url.rstrip("/")
    # 本机部署检查直接访问入口，避免被系统代理转发。
    client = build_opener(ProxyHandler({}), HTTPCookieProcessor(CookieJar()))

    def request(path: str, payload: dict | None = None):
        data = json.dumps(payload).encode() if payload is not None else None
        return client.open(Request(base_url + path, data=data, headers={
            "Content-Type": "application/json", "Origin": base_url,
        }), timeout=60)

    def get_json(path: str, payload: dict | None = None):
        with request(path, payload) as response:
            return json.load(response)

    health = get_json("/api/health")
    if health.get("status") != "ready" or not health.get("chunks"):
        raise RuntimeError("知识服务尚未就绪或证据为空。")
    with request("/") as response:
        if "text/html" not in response.headers.get("Content-Type", ""):
            raise RuntimeError("网页入口未返回 HTML。")
        html = response.read().decode("utf-8")
    assets = re.findall(r'(?:src|href)="(/assets/[^\"]+)"', html)
    if not assets:
        raise RuntimeError("网页未引用构建后的静态资源。")
    for asset in assets:
        with request(asset) as response:
            if "text/html" in response.headers.get("Content-Type", "") or not response.read():
                raise RuntimeError(f"静态资源无效：{asset}")
    catalog = get_json("/api/knowledge")
    if not catalog.get("count"):
        raise RuntimeError("知识目录为空。")
    # 始终使用内置公共资料和本地证据，不触发外部模型调用。
    payload = {"question": "什么是 Agentic RAG？", "scope": "public", "allow_model": False}
    answer = get_json("/api/ask", payload)
    if not answer.get("answer") or not answer.get("citations"):
        raise RuntimeError("问答未返回正文或引用。")
    reference = answer["citations"][0]
    source = get_json("/api/knowledge/" + reference["doc_id"])
    if source.get("sha256") != reference.get("sha256"):
        raise RuntimeError("引用与原文摘要不一致。")
    progress, result = [], None
    with request("/api/ask/stream", payload) as response:
        if not response.headers.get("Content-Type", "").startswith("text/event-stream"):
            raise RuntimeError("流式问答未返回 SSE。")
        event = ""
        for raw in response:
            line = raw.decode("utf-8").rstrip("\r\n")
            if line.startswith("event: "):
                event = line[7:]
            elif line.startswith("data: "):
                data = json.loads(line[6:])
                if event == "error":
                    raise RuntimeError(f"流式问答出错：{data}")
                if event == "progress":
                    progress.append(data)
                elif event == "result":
                    result = data
    if not result or not result.get("citations") or not progress or progress != result.get("trace"):
        raise RuntimeError("流式结果或检索过程不完整。")
    print(json.dumps({"url": base_url, **health, "assets": len(assets)}, ensure_ascii=False))
    print("已通过网页、静态资源、知识目录、问答、原文引用与 SSE 检查。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8088", help="部署后的网页入口")
    args = parser.parse_args()
    try:
        check(args.url)
    except (URLError, TimeoutError, ValueError, KeyError, RuntimeError) as exc:
        raise SystemExit(f"部署检查失败：{exc}") from None


if __name__ == "__main__":
    main()
