import { defineConfig, loadEnv } from 'vite'
import vue from '@vitejs/plugin-vue'
import type { IncomingMessage } from 'node:http'

const localReviewHosts = new Set(['127.0.0.1:5173', 'localhost:5173', '[::1]:5173'])

// 代理改写 Host 前核对浏览器的实际来路；共享代理不能把远程请求变成本机审核。
export function guardLocalReview(req: Pick<IncomingMessage, 'headers' | 'socket'>, target: string) {
  if (!req.headers['x-okb-review-ui']) return
  const peer = req.socket.remoteAddress
  const localPeer = peer === '127.0.0.1' || peer === '::1' || peer === '::ffff:127.0.0.1'
  const forwarded = ['forwarded', 'x-forwarded-for', 'x-real-ip', 'x-forwarded-host'].some(key => key in req.headers)
  const localTarget = ['127.0.0.1', 'localhost', '[::1]'].includes(new URL(target).hostname)
  if (!localPeer || !localReviewHosts.has(req.headers.host ?? '') || forwarded || !localTarget) delete req.headers['x-okb-review-ui']
}

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), 'VITE_')
  const okbTarget = env.VITE_OKB_PROXY_TARGET || 'http://127.0.0.1:18090'
  const baseOkbTarget = env.VITE_BASEOKB_PROXY_TARGET || 'http://127.0.0.1:18091'
  return {
    plugins: [vue()],
    build: {
      rollupOptions: {
        output: {
          // echarts 体积大且仅图谱页使用，单独成块避免拖大 OkbConsole chunk
          manualChunks: { echarts: ['echarts'] },
        },
      },
    },
    server: {
      host: '127.0.0.1',
      proxy: {
        '/v1': { target: env.VITE_API_PROXY_TARGET || 'http://127.0.0.1:8000', changeOrigin: true },
        // 诊断编排服务（Python/LangGraph，SSE 流式）——必须先于 /api 匹配
        '/api/diagnosis': { target: env.VITE_DIAGNOSIS_PROXY_TARGET || 'http://127.0.0.1:8100', changeOrigin: true },
        // BaseOKB 独立服务（专属前缀，必须先于 /api 匹配）
        '/api/baseokb': { target: baseOkbTarget, changeOrigin: true },
        // OKB 故障知识图谱后端（独立服务，REST /api/v1/*）
        '/api': { target: okbTarget, changeOrigin: true, bypass(req) { guardLocalReview(req, okbTarget) } },
      },
    },
    preview: { host: '127.0.0.1' },
  }
})
