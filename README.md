# 安知 · 网络安全知识库问答系统

基于 Vue 3、FastAPI 和 LangGraph 的 Agentic RAG 应用。从内置安全资料和用户导入的文档中检索证据，提供中文回答、检索过程和可定位的原文引用。

默认使用本地证据整理，无需配置生成模型的 API Key。可选接入本机 Ollama 或兼容 OpenAI Chat Completions 的 HTTPS 服务。

## 功能

- **安全知识问答**：覆盖应用安全、身份与访问、基础设施、应急响应、风险治理、数据合规和 AI 安全。
- **有界检索循环**：规划检索任务、核验证据，缺少依据时改写并补查一次，仍不足时明确提示缺口。
- **混合检索**：BM25 与本地 BGE 中文向量结合，编码器不可用时降级为关键词检索。
- **原文溯源**：点击引用编号查看发布方、章节或页码、摘录和来源文件 SHA-256，并定位库内片段。
- **个人知识库**：导入 PDF、TXT、Markdown，按全部、内置、个人或单份资料检索，支持删除。
- **对话工作区**：流式检索进度、继续提问、停止生成、失败重试、收藏、历史搜索和主题切换。
- **两种运行方式**：本机由 Python 托管网页；Docker 使用 Nginx → Spring Boot 网关 → FastAPI。

## 本机启动

需要 Python 3.12。首次构建网页需要 Node.js，推荐使用项目 CI 中的 Node.js 24（24.15.0 或更高的 24.x 版本）。请在项目根目录运行。

Windows PowerShell：

```powershell
py -3.12 run.py --port 8088
```

Linux / macOS：

```bash
python3.12 run.py --port 8088
```

启动器会准备 `model/.venv`、安装锁定的 Python 依赖并构建网页。启动后访问 <http://127.0.0.1:8088/>。已有构建产物时，可跳过网页构建：

```powershell
py -3.12 run.py --port 8088 --skip-build
```

只检查依赖、页面产物和知识库：

```powershell
py -3.12 run.py --skip-build --check
```

### 使用本机模型

安装并启动 Ollama，先准备模型：

```powershell
ollama pull qwen3:1.7b
py -3.12 run.py --port 8088 --ollama
```

页面显示“本机模型辅助回答”，可切换为“仅用本地证据”。模型不可用或返回内容未通过校验时，回退至本地证据。

### 使用其他模型服务

参考 [.env.example](.env.example) 在根目录 `.env` 中配置，或设置同名进程环境变量：

```dotenv
SEC_LLM_ENABLED=true
SEC_LLM_BASE_URL=https://your-model-service.example/v1
SEC_LLM_MODEL=your-model
SEC_LLM_API_KEY=your-key
```

外部模型需要在页面手动启用。查询范围含个人资料时，前后端均关闭模型调用。法规条文直接使用本地证据。

## Docker Compose

需要已启动的 Docker Engine / Docker Desktop：

```powershell
docker compose --env-file .env.example config --quiet
docker compose up --build -d --wait --wait-timeout 240
docker compose ps
python scripts/check_deployment.py
```

访问 <http://127.0.0.1:8088/>。默认只将网页端口绑定到本机，网关和知识服务在容器网络内使用。个人资料保存在 `personal-kb` 命名卷。

`--wait` 会等待三个服务的健康检查通过；网页容器同时检查静态页面和经网关转发的知识服务。验证脚本只依赖 Python 标准库，检查页面资源、目录、普通问答、引用和 SSE，不调用生成模型。自定义端口时使用 `python scripts/check_deployment.py --url http://127.0.0.1:端口`。

Compose 自动读取根目录 `.env`。可按 [.env.example](.env.example) 新建或编辑配置，已有文件中需保留自己的设置。支持 `SEC_WEB_PORT`、`SEC_ALLOWED_HOSTS`、镜像仓库和可选模型，以及以下构建下载源：

| 配置 | 用途 |
| --- | --- |
| `SEC_IMAGE_REGISTRY` | 基础镜像仓库前缀 |
| `SEC_PIP_INDEX` | Python 包索引 |
| `SEC_DEBIAN_MIRROR` | Debian 镜像根地址，须同时提供 `/debian` 和 `/debian-security` |
| `SEC_MAVEN_MIRROR` | Maven Central 镜像地址 |
| `SEC_NPM_REGISTRY` | npm 包仓库 |

默认使用官方 HTTPS 下载源。更换源后重新构建对应服务；Maven 下载缓存保存在 Docker 构建缓存中。构建代理可通过 Docker 的 `HTTP_PROXY`、`HTTPS_PROXY` 构建参数传入，Java 的代理参数通过 `MAVEN_OPTS` 构建参数传入，无需写入镜像配置。

容器连接本机 Ollama 的默认端点为 `http://host.docker.internal:11434/api`；启用前还需确保 Ollama 能接收来自容器的连接。

### 更新、排查与停止

在项目根目录执行：

```powershell
# 更新代码后重新构建并等待服务就绪
docker compose up --build -d --wait --wait-timeout 240
python scripts/check_deployment.py

# 查看启动失败或健康检查异常的日志
docker compose logs --tail=100 model backend frontend

# 停止并删除容器、网络，保留个人资料命名卷
docker compose down
```

需要保留个人资料时，不要给 `down` 添加 `--volumes`（或 `-v`）。本机 `model/var` 与 Docker 命名卷互相独立，不会自动迁移。

## Agentic RAG 流程

```mermaid
flowchart LR
    A[问题与范围检查] --> B[规划检索任务]
    B --> C[BM25 与本地向量检索]
    C --> D[核验证据覆盖]
    D -->|缺少依据且尚未补查| E[改写检索词]
    E --> C
    D -->|证据充分或达到上限| F[整理回答与引用]
    F --> G[流式返回结果]
```

这是由 LangGraph 编排的有界工作流：规划与证据判断以规则为主，生成模型可辅助补充检索词、逐条整理公共证据。最多执行两轮检索，不会自主运行命令或访问任意网站。页面展示检索动作与结果。

模型输出会核验结构、证据编号、关键词、数字和限制词。这些检查不能证明语义完全正确，重要结论仍需核对原文。

## 知识来源与更新

当前内置 **50 份资料、523 条证据**。包括国内网络安全与个人信息保护相关法规，以及 NIST、OWASP、CISA 和 LangChain 公开资料。完整清单、固定下载地址和文件摘要见 [sources.json](model/knowledge/sources.json)。

- [notes](model/knowledge/notes)：中文防护要点与原文定位信息。
- [corpus.jsonl](model/knowledge/corpus.jsonl)：法规条文或指南选摘，保留章节、页码、中文要点和原文。
- `model/knowledge/raw/`：构建语料使用的原始快照，不纳入版本管理。
- `model/knowledge/encoder/` 与 `vectors.npz`：本地编码器和公共资料向量。

在 `model` 目录使用项目虚拟环境执行：

```powershell
.\.venv\Scripts\python.exe scripts/build_knowledge.py --download
.\.venv\Scripts\python.exe -m app.rag.embeddings
```

Linux / macOS 将解释器换成 `./.venv/bin/python`。下载器核对固定 SHA-256；上游内容变化时会停止，需要复核来源清单和摘录后再重建。更新中文要点后也需要重新生成语料与向量。

来源版本以清单为准。指南提供选摘，不代表已覆盖来源全文。第三方内容遵循各自许可，OWASP 说明见 [OWASP-LICENSE.md](model/knowledge/OWASP-LICENSE.md)。

## 开发与验证

前端开发，在 `frontend` 目录运行：

```powershell
npm ci
npm run dev
```

Vite 默认将 `/api` 代理至 `http://127.0.0.1:8000`，可用 `SEC_API_TARGET` 指定 Java 网关。另开终端，从 `model` 目录启动知识服务：

```powershell
.\.venv\Scripts\python.exe -m app.main
```

前端检查，在 `frontend` 目录运行：

```powershell
npm test
npm run lint
npm run build
```

后端与网关检查，在项目根目录运行：

```powershell
.\model\.venv\Scripts\python.exe -m pip install -r model/requirements-dev.txt
.\model\.venv\Scripts\python.exe -m pytest -q model/tests
mvn -B -f backend/security-server/pom.xml verify
.\model\.venv\Scripts\python.exe scripts/check_gateway.py
```

网关脚本在临时目录与随机本机端口启动服务，检查目录、原文、导入、Cookie 会话隔离、流式回答和删除，结束后清理测试服务。

## 数据与配置

| 配置 | 用途 |
| --- | --- |
| `SEC_WEB_PORT` | 工作台端口，默认 `8088` |
| `SEC_HOST` / `SEC_PORT` | 独立知识服务监听地址与端口 |
| `SEC_DATA_DIR` | 个人资料目录，默认 `model/var` |
| `SEC_VECTORS` | `0` 关闭向量，仅使用 BM25 |
| `SEC_COOKIE_SECURE` | `1` 强制仅在 HTTPS 下发送资料访问 Cookie |
| `SEC_ALLOWED_HOSTS` | 允许访问的主机名，逗号分隔 |
| `SEC_LLM_ENABLED` | 是否配置生成模型，默认关闭 |
| `SEC_LLM_BASE_URL` / `SEC_LLM_MODEL` / `SEC_LLM_API_KEY` | 模型端点、名称与密钥 |

进程环境变量优先于根目录 `.env`，根目录配置优先于 `model/.env`。`--port` 显式指定的端口优先。

对话与收藏保存在浏览器 `localStorage`。个人文件的文本和索引保存在服务端，通过当前浏览器的 Cookie 隔离访问；这不是账号登录系统。清除 Cookie 后不能继续访问原个人空间，建议先删除不再需要的资料。

上传限单份 5 MB、PDF 最多 100 页、每个浏览器最多 12 份。扫描型 PDF 需要先做 OCR。

## 目录

忽略规则统一在根目录 [.gitignore](.gitignore) 维护。日志、测试缓存、构建产物、环境配置和个人资料不纳入版本管理；本地编码器、语料、向量和第三方许可属于运行所需资源，应保留。旧版代码和临时下载不参与当前构建。

```text
frontend/                 Vue 工作区与前端测试
model/app/agents/         检索规划、证据判断、LangGraph 与可选生成模型
model/app/rag/            知识目录、BM25、向量检索与个人资料存储
model/app/api/            问答、流式事件与资料接口
model/knowledge/          来源清单、中文要点、语料及本地向量
model/scripts/            资料下载、校验与语料构建
model/tests/              问答、接口、隔离与模型边界测试
backend/security-server/  Spring Boot HTTP / SSE 网关
scripts/check_gateway.py  跨服务验证
scripts/check_deployment.py 已部署网页与问答链路验证
run.py                    本机启动器
docker-compose.yml        三服务容器编排
```
