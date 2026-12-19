import { fileURLToPath } from 'node:url'
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

const viewsPath = mode => fileURLToPath(new URL(
  mode === 'test' ? './tests/eagerViews.js' : './src/components/lazyViews.js',
  import.meta.url,
))

export default defineConfig(({ mode }) => ({
  plugins: [react()],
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
