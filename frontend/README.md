# 安知前端

Vue 3 与 Vite 实现的网络安全知识问答工作区。完整启动方式、模型配置和知识库说明见 [项目 README](../README.md)。

推荐 Node.js 24.15.0 或更高的 24.x 版本，在当前目录执行：

```bash
npm ci
npm run dev
```

开发服务器默认将 `/api` 代理至 `http://127.0.0.1:8000`。可设置 `SEC_API_TARGET` 指向其他知识服务或 Java 网关。

```bash
npm test
npm run lint
npm run build
```

Vitest 覆盖事件流解析、来源定位与工作区交互；页面交互使用 jsdom 和 Vue Test Utils，无需启动知识服务或模型。真实浏览器的布局与视觉效果需要另行验证。

构建结果位于 `dist/`，可由根目录 `run.py` 或 Docker 中的 Nginx 托管。
