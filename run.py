"""构建并启动安知本地工作台。首次使用需要 Python 3.12 和 Node.js。"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
MODEL = ROOT / "model"
WEB = ROOT / "frontend"
PYTHON = MODEL / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def run(*args, cwd=MODEL, env=None):
    subprocess.run(args, cwd=cwd, env=env, check=True)


def prepare_python():
    if not PYTHON.is_file():
        if sys.version_info[:2] != (3, 12):
            raise SystemExit("请使用 Python 3.12 首次启动，例如 py -3.12 run.py。")
        print("正在创建 Python 虚拟环境…", flush=True)
        run(sys.executable, "-m", "venv", ".venv")
    # 已满足锁定版本时无需访问包仓库。始终使用解释器路径，兼容移动过的工作区。
    result = subprocess.run([PYTHON, "-c", """
import importlib.metadata as m
import pathlib, sys
if sys.version_info[:2] != (3, 12):
    sys.exit(2)
installed = {p.name.lower().replace('_','-'): p.version for p in m.distributions() if p.name}
for line in pathlib.Path('requirements.lock').read_text('utf-8').splitlines():
    if '==' in line and not line.lstrip().startswith('#'):
        name, version = line.strip().split('==', 1)
        if installed.get(name.lower().replace('_','-')) != version:
            sys.exit(1)
"""], cwd=MODEL)
    if result.returncode == 2:
        raise SystemExit("model/.venv 的 Python 版本不匹配，请使用 Python 3.12 创建虚拟环境。")
    if result.returncode:
        print("正在安装锁定的 Python 依赖…", flush=True)
        run(PYTHON, "-m", "pip", "install", "-r", "requirements.lock")


def build_web():
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    if not npm:
        raise SystemExit("构建网页需要 Node.js 和 npm。已有 frontend/dist 时可使用 --skip-build。")
    if not (WEB / "node_modules/vite/package.json").is_file():
        run(npm, "ci", "--no-audit", "--no-fund", cwd=WEB)
    run(npm, "run", "build", cwd=WEB)


def ollama_url():
    # Ollama 的监听地址可为通配地址，客户端仅访问本机。
    host = os.getenv("OLLAMA_HOST") or "127.0.0.1:11434"
    url = urlsplit(host if "://" in host else f"http://{host}")
    if url.hostname not in {"127.0.0.1", "localhost", "::1", "0.0.0.0", "::"} or url.scheme != "http":
        raise SystemExit("--ollama 仅用于本机 HTTP 服务。其他端点请显式配置 SEC_LLM_BASE_URL。")
    return f"http://127.0.0.1:{url.port or 11434}/api"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, help="本机端口，默认读取 SEC_WEB_PORT 或使用 8088")
    parser.add_argument("--skip-build", action="store_true", help="直接使用已有的网页构建产物")
    parser.add_argument("--ollama", action="store_true", help="本次启用本机 Ollama 的 qwen3:1.7b 模型")
    parser.add_argument("--check", action="store_true", help="检查运行环境和知识库，完成后退出")
    args = parser.parse_args()
    if args.port is not None and not 1 <= args.port <= 65535:
        parser.error("端口应为 1 至 65535")
    prepare_python()
    if not args.skip_build:
        build_web()
    if not (WEB / "dist/index.html").is_file():
        raise SystemExit("未找到 frontend/dist/index.html，请移除 --skip-build 后重新运行。")
    env = dict(os.environ, PYTHONUTF8="1", SEC_HOST="127.0.0.1", SEC_STATIC_DIR=str(WEB / "dist"))
    if args.port:
        env["SEC_PORT"] = str(args.port)
    if args.ollama:
        env.update(SEC_LLM_ENABLED="true", SEC_LLM_BASE_URL=ollama_url(),
                   SEC_LLM_MODEL="qwen3:1.7b", SEC_LLM_API_KEY="")
        print(f"已选择本机模型 {env['SEC_LLM_MODEL']} · {env['SEC_LLM_BASE_URL']}", flush=True)
    if args.check:
        run(PYTHON, "-c", """
from pathlib import Path
from tempfile import TemporaryDirectory
from fastapi.testclient import TestClient
from app.main import create_app
with TemporaryDirectory() as folder, TestClient(create_app(Path(folder)), base_url='http://127.0.0.1') as client:
    r = client.get('/api/health')
    r.raise_for_status()
    client.get('/').raise_for_status()
    print(r.json())
""", env=env)
        return
    run(PYTHON, "-m", "app.main", "--web", env=env)


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as exc:
        raise SystemExit(exc.returncode) from None
    except KeyboardInterrupt:
        pass
