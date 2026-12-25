// Worker entry: one bake per jobId, progress out, buffers transferred, cancel honoured.
import { bake, measureSpeed } from './bake.mjs'

const jobs = new Map()

self.onmessage = async ({ data }) => {
  const { type, jobId, spec } = data || {}
  if (type === 'cancel') { const job = jobs.get(jobId); if (job) job.cancelled = true; return }
  if (type === 'measure') {
    try { self.postMessage({ type: 'speed', samplesPerSec: await measureSpeed() }) }
    catch (error) { self.postMessage({ type: 'failed', jobId, reason: String(error?.message || error) }) }
    return
  }
  if (type !== 'bake' || !jobId || jobs.has(jobId)) return
  const job = { cancelled: false }
  jobs.set(jobId, job)
  try {
    const result = await bake(spec || {}, {
      cancelled: () => job.cancelled,
      onProgress: (progress, samples) => self.postMessage({ type: 'progress', jobId, progress, samples }),
    })
    const buffers = [result.positions, result.normals, result.colors, result.indices, result.heights].filter(Boolean).map(a => a.buffer)
    self.postMessage({ type: 'done', jobId, result }, buffers)
  } catch (error) {
    self.postMessage(error?.name === 'BakeCancelled' ? { type: 'cancelled', jobId } : { type: 'failed', jobId, reason: String(error?.message || error) })
  } finally {
    jobs.delete(jobId)
  }
}
