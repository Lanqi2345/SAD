import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

export default defineConfig({
  plugins: [vue()],
  server: {
    proxy: {
      '/api': 'http://127.0.0.1:8000',
      '/_AMapService/': {
        target: 'http://127.0.0.1:8000',
        rewrite: path => path.replace(/^\/_AMapService\//, '/api/map/sdk/'),
      },
    },
  },
})
