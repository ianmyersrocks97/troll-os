import type { CartridgeManifest } from './cartridge';

export interface PwaEnvironment {
  userAgent: string;
  hasWebGpu: boolean;
  isStandalonePwa: boolean;
  persistedStorage: boolean;
  daysSinceLastActive: number;
  deviceMemoryGb?: number;
  maxTouchPoints?: number;
}

export interface PwaGuardrailReport {
  isIosSafari: boolean;
  webGpuAllowed: boolean;
  minWebGpuParamsB: number;
  maxWebGpuParamsB: number;
  requiredQuantization: 'Q4';
  dirtyMemoryCapMb: number;
  allowMultiSlotSwap: false;
  storageEvictionWarning: string | null;
  jetsamWarning: string | null;
}

const IOS_SAFARI_RE = /(?:iPhone|iPad|iPod)/i;
const IOS_JETSAM_CAP_MB = 1536; // ~1.5 GB safe dirty memory ceiling below ~1.5-2.0 GB Jetsam kill
const GENERAL_BROWSER_CAP_MB = 2048;

/**
 * Tier 1 Web App / PWA Hard Guardrails (Spec §2):
 * - WebGPU local fallback strictly capped at 0.35B-1.5B Q4 models on mobile browsers.
 * - Detects iOS Safari Jetsam limits (~1.5-2.0 GB dirty memory) & 7-day idle storage eviction.
 * - Never attempts heavy multi-slot local model swapping in the browser.
 */
export function evaluatePwaGuardrails(env: PwaEnvironment): PwaGuardrailReport {
  // Detect both standard iPhone/iPad UAs AND iPadOS desktop-mode UA (Macintosh + maxTouchPoints > 1)
  const isIpadDesktopUa = /Macintosh/i.test(env.userAgent) && (env.maxTouchPoints ?? 0) > 1;
  const isIosSafari = IOS_SAFARI_RE.test(env.userAgent) || isIpadDesktopUa;
  const dirtyMemoryCapMb = isIosSafari ? IOS_JETSAM_CAP_MB : GENERAL_BROWSER_CAP_MB;

  let storageEvictionWarning: string | null = null;
  if (isIosSafari && !env.persistedStorage && !env.isStandalonePwa) {
    storageEvictionWarning =
      env.daysSinceLastActive >= 6
        ? 'Safari may evict cached local weights after 7 idle days; add Trollie to Home Screen or sync from your PC.'
        : 'Safari evicts non-persistent web storage after 7 idle days; install as PWA or stream from your Home PC.';
  } else if (!env.persistedStorage && env.daysSinceLastActive >= 7) {
    storageEvictionWarning = 'Browser storage is non-persistent and may have been evicted after 7 idle days; re-sync cartridges from PC.';
  }

  const jetsamWarning = isIosSafari
    ? 'iOS Safari enforces a strict ~1.5-2.0 GB Jetsam dirty-memory limit; local WebGPU fallback is capped at <=1.5B Q4 and heavy tasks will offload to your PC.'
    : null;

  return {
    isIosSafari,
    webGpuAllowed: env.hasWebGpu,
    minWebGpuParamsB: 0.35,
    maxWebGpuParamsB: 1.5,
    requiredQuantization: 'Q4',
    dirtyMemoryCapMb,
    allowMultiSlotSwap: false,
    storageEvictionWarning,
    jetsamWarning,
  };
}

export function canRunCartridgeInPwa(
  cartridge: CartridgeManifest,
  report: PwaGuardrailReport,
): { allowed: boolean; reason: string } {
  if (!report.webGpuAllowed) {
    return { allowed: false, reason: 'WebGPU unavailable; use Home PC Bridge over LAN/Tailscale.' };
  }
  if (cartridge.engine !== 'webgpu') {
    return { allowed: false, reason: `Browser PWA only runs engine="webgpu" (got ${cartridge.engine}).` };
  }
  if (cartridge.slot_type === 'heavy_worker' || cartridge.slot_type === 'media_worker') {
    return { allowed: false, reason: 'Heavy multi-slot local model swapping is forbidden in browser PWA; offload to Home PC.' };
  }
  if (cartridge.estimated_vram_mb > report.dirtyMemoryCapMb) {
    return {
      allowed: false,
      reason: `Estimated ${cartridge.estimated_vram_mb} MB exceeds PWA dirty-memory guardrail (${report.dirtyMemoryCapMb} MB).`,
    };
  }
  const params = cartridge.params_billions;
  if (typeof params !== 'number' || params < report.minWebGpuParamsB || params > report.maxWebGpuParamsB) {
    return {
      allowed: false,
      reason: `PWA WebGPU fallback requires explicit params_billions within ${report.minWebGpuParamsB}B-${report.maxWebGpuParamsB}B Q4 (got ${params ?? 'unspecified'}).`,
    };
  }
  if (!cartridge.quantization || !cartridge.quantization.toUpperCase().startsWith('Q4')) {
    return {
      allowed: false,
      reason: `PWA WebGPU fallback requires explicit Q4 quantization (got ${cartridge.quantization ?? 'unspecified'}).`,
    };
  }
  return { allowed: true, reason: 'Approved for Tier 1 PWA WebGPU local fallback.' };
}
