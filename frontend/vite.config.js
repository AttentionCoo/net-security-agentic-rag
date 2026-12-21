import { fileURLToPath, URL } from 'node:url'
import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

// 本地可直接连模型服务，也可设置 SEC_API_TARGET=http://127.0.0.1:8080 验证网关。
const proxy = { '/api': { target: globalThis.process.env.SEC_API_TARGET || 'http://127.0.0.1:8000' } }

export default defineConfig({
  plugins: [vue()],
  resolve: { alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) } },
  server: { port: 5173, proxy },
  preview: { proxy },
})
