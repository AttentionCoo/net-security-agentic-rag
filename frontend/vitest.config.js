import { defineConfig, mergeConfig } from 'vitest/config'
import vue from '@vitejs/plugin-vue'
import viteConfig from './vite.config.js'

export default mergeConfig({ ...viteConfig, plugins: [] }, defineConfig({
  // 测试沿用页面资源 URL，避免 Windows 下将根路径转换为文件 URL。
  plugins: [vue({ template: { transformAssetUrls: false } })],
  test: {
    include: ['tests/**/*.test.js'],
    restoreMocks: true,
    clearMocks: true,
    unstubGlobals: true,
  },
}))
