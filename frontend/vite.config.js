import { fileURLToPath } from 'node:url'
import { defineConfig, loadEnv } from 'vite'
import react from '@vitejs/plugin-react'

const viewsPath = mode => fileURLToPath(new URL(
  mode === 'test' ? './tests/eagerViews.js' : './src/components/lazyViews.js',
  import.meta.url,
))

function prodSecurityMeta(apiBaseUrl) {
  let apiOrigin = ''
  if (apiBaseUrl) {
    try {
      const parsed = new URL(apiBaseUrl)
      if (parsed.protocol === 'https:' || parsed.protocol === 'http:') {
        apiOrigin = ` ${parsed.origin}`
      }
    } catch { /* ignore invalid env URL */ }
  }
  const csp = [
    "default-src 'self'",
    "script-src 'self' 'wasm-unsafe-eval'",
    "style-src 'self' 'unsafe-inline'",
    "font-src 'self' data:",
    "img-src 'self' data: blob:",
    "media-src 'self' blob: data:",
    `connect-src 'self' blob: data:${apiOrigin}`,
    "worker-src 'self' blob:",
    'frame-src blob:',
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
  ].join('; ')
  return {
    name: 'prod-security-meta',
    apply: 'build',
    transformIndexHtml() {
      return [{
        tag: 'meta',
        attrs: { 'http-equiv': 'Content-Security-Policy', content: csp },
        injectTo: 'head-prepend',
      }]
    },
  }
}

function pruneFontSubsets() {
  const loraDropRe = /\/\*\s*lora-(?:cyrillic-ext|cyrillic|math|symbols)-[^*]*\*\/\s*@font-face\s*\{[^}]*\}\s*/g
  const woffFallbackRe = /,\s*url\([^)]+\.woff\)\s*format\(['"]woff['"]\)/g
  return {
    name: 'prune-font-subsets',
    enforce: 'pre',
    transform(code, id) {
      const cleanId = id.replace(/\\/g, '/').split('?')[0]
      if (cleanId.endsWith('/@fontsource-variable/lora/index.css')) {
        const next = code.replace(loraDropRe, '')
        return next !== code ? { code: next, map: null } : null
      }
      if (/\/@fontsource\/be-vietnam-pro\/[^/]+\.css$/.test(cleanId)) {
        const next = code.replace(woffFallbackRe, '')
        return next !== code ? { code: next, map: null } : null
      }
      return null
    },
  }
}

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), 'VITE_')
  return {
    plugins: [pruneFontSubsets(), prodSecurityMeta(env.VITE_API_BASE_URL), react()],
    resolve: {
      alias: {
        '@views': viewsPath(mode),
        '@adminViews': fileURLToPath(new URL(
          mode === 'test' ? './tests/eagerAdminViews.js' : './src/components/lazyAdminViews.js',
          import.meta.url,
        )),
      },
    },
    server: { proxy: { '/api': 'http://127.0.0.1:8000', '/health': 'http://127.0.0.1:8000' } },
    build: {
      rollupOptions: {
        output: {
          assetFileNames: asset => asset.names?.includes('vie.traineddata.gz')
            ? 'assets/ocr-[hash]/vie.traineddata.gz' : 'assets/[name]-[hash][extname]',
          manualChunks(id) {
            if (id.includes('node_modules/react') || id.includes('node_modules/scheduler')) {
              return 'react-vendor'
            }
          },
        },
      },
    },
  }
})
