"""通过独立数据目录运行真实服务，不使用开发机的模型、环境密钥或个人资料。"""

from pathlib import Path
from tempfile import TemporaryDirectory

import pytest
from fastapi.testclient import TestClient

from app.main import create_app


@pytest.fixture(scope="session", params=["1", "0"], ids=["hybrid", "bm25"])
def api(request):
    with TemporaryDirectory() as directory, pytest.MonkeyPatch.context() as env:
        folder = Path(directory)
        env.setenv("SEC_VECTORS", request.param)
        env.setenv("SEC_LLM_ENABLED", "false")
        env.setenv("SEC_COOKIE_SECURE", "0")
        env.setenv("SEC_ALLOWED_HOSTS", "testserver")
        with TestClient(create_app(data_dir=folder, dist=folder / "no-ui")) as client:
            yield client
