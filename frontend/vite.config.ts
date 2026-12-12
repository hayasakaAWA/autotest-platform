import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// 开发时前端 5173，后端 8000，通过代理打通，避免跨域与 token 配置麻烦。
export default defineConfig({
  plugins: [react()],
  server: {
    host: '127.0.0.1',
    port: 5173,
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
    },
  },
  build: {
    outDir: 'dist',
    chunkSizeWarningLimit: 1500,
    rollupOptions: {
      output: {
        // antd + echarts 体积大，单独拆包，首屏更快，也避免单文件过大告警
        manualChunks: {
          react: ['react', 'react-dom', 'react-router-dom'],
          antd: ['antd', '@ant-design/icons'],
          echarts: ['echarts'],
        },
      },
    },
  },
})
