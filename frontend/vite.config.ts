import { defineConfig, loadEnv, type Plugin } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { validateApiConfig } from './src/api/config.ts'

function validateProductionApiPlugin(env: Record<string, string>, isProdBuild: boolean): Plugin {
  return {
    name: 'validate-api-config',
    configResolved() {
      if (!isProdBuild) return
      const result = validateApiConfig({
        VITE_API_URL: env.VITE_API_URL,
        VITE_ALLOW_SAME_ORIGIN_API: env.VITE_ALLOW_SAME_ORIGIN_API,
        PROD: true,
      })
      if (result.error) {
        throw new Error(result.error)
      }
    },
  }
}

export default defineConfig(({ command, mode }) => {
  const env = loadEnv(mode, process.cwd(), '')
  const mergedEnv = {
    ...env,
    // Preserve explicit empty process.env overrides (e.g. Docker nginx builds passing VITE_API_URL="")
    ...(process.env.VITE_API_URL !== undefined ? { VITE_API_URL: process.env.VITE_API_URL } : {}),
    ...(process.env.VITE_ALLOW_SAME_ORIGIN_API !== undefined
      ? { VITE_ALLOW_SAME_ORIGIN_API: process.env.VITE_ALLOW_SAME_ORIGIN_API }
      : {}),
  }
  const proxyTarget = env.VITE_PROXY_TARGET || process.env.VITE_PROXY_TARGET || 'http://localhost:8000'
  const isProdBuild = command === 'build' && mode === 'production'

  return {
    plugins: [react(), tailwindcss(), validateProductionApiPlugin(mergedEnv, isProdBuild)],
    server: {
      port: 5173,
      host: '0.0.0.0',
      proxy: {
        '/api': {
          target: proxyTarget,
          changeOrigin: true,
        },
      },
    },
  }
})
