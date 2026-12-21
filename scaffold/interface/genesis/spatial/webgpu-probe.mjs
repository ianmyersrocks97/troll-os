// H1b: WebGPU is logged, never selected. WebGL2 stays the default render path.
// Only the presence of navigator.gpu is read: no adapter is requested, so the probe touches no GPU.
export function probeWebGPU(nav = globalThis.navigator, log = () => {}) {
  const result = {available: Boolean(nav?.gpu), used: false, default: 'webgl2'}
  log(`webgpu probe: navigator.gpu ${result.available ? 'present' : 'absent'}; render path stays ${result.default}`)
  return result
}
