import { createWorker } from 'tesseract.js'
import workerPath from 'tesseract.js/dist/worker.min.js?url'
import corePath from 'tesseract.js-core/tesseract-core-lstm.wasm.js?url'
import language from '@tesseract.js-data/vie/4.0.0_best_int/vie.traineddata.gz?url'

export async function localOcr() {
  const langPath = new URL('.', new URL(language, location.href)).href
  const worker = await createWorker('vie', 1, {
    langPath,
    workerPath,
    corePath,
    workerBlobURL: false,
    cacheMethod: 'write',
  })
  return {
    async read(page) {
      const original = page.getViewport({ scale: 1 })
      const viewport = page.getViewport({
        scale: Math.min(3, 2200 / Math.max(original.width, original.height)),
      })
      const canvas = document.createElement('canvas')
      canvas.width = Math.ceil(viewport.width)
      canvas.height = Math.ceil(viewport.height)
      try {
        await page.render({ canvasContext: canvas.getContext('2d'), viewport }).promise
        return (await worker.recognize(canvas)).data.text
      } finally {
        canvas.width = canvas.height = 0
      }
    },
    close: () => worker.terminate(),
  }
}
