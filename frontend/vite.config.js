import vue from '@vitejs/plugin-vue'
import { defineConfig } from 'vite'

// 产物为纯静态文件（frontend/dist），由 FastAPI 同源挂载；
// 开发模式经 proxy 直连本地后端，免 CORS。
export default defineConfig({
  plugins: [vue()],
  base: './',
  server: {
    port: 5173,
    proxy: { '/api': 'http://127.0.0.1:8000' }
  },
  build: {
    outDir: 'dist',
    emptyOutDir: true
  }
})
