import { fileURLToPath } from 'node:url'
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

const viewsPath = mode => fileURLToPath(new URL(
  mode === 'test' ? './tests/eagerViews.js' : './src/components/lazyViews.js',
  import.meta.url,
))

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

export default defineConfig(({ mode }) => ({
  plugins: [pruneFontSubsets(), react()],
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
}))
