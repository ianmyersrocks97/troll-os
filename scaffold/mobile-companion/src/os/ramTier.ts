import type { CartridgeManifest } from './cartridge';

export type RamTierId = 'A' | 'B' | 'C';

export interface RamTierProfile {
  tier: RamTierId;
  label: string;
  totalRamGb: number;
  minParamsB: number;
  maxParamsB: number;
  maxCtx: number;
  maxSlot1VramMb: number;
  allowConcurrentSlot2: boolean;
}

export interface CartridgeFitEvaluation {
  fitsLocally: boolean;
  lockedCtx: number;
  recommendedAction: 'run_local' | 'unload_slot1_for_slot2' | 'offload_to_pc';
  reason: string;
}

/**
 * Hardware-Aware RAM Auto-Tier Detector (Spec §4):
 * - Tier A (4-6 GB RAM): 0.5B-2B Q4 models, max n_ctx = 2048.
 * - Tier B (8 GB RAM):   2B-3B Q4 models, max n_ctx = 4096.
 * - Tier C (12 GB+ RAM): 4B+ Q4 models, max n_ctx = 8192 (4096+).
 */
export function detectRamTier(totalRamBytesOrGb: number, unit: 'gb' | 'bytes' = 'gb'): RamTierProfile {
  const rawGb = unit === 'bytes' ? totalRamBytesOrGb / (1024 ** 3) : totalRamBytesOrGb;
  const totalRamGb = Number.isFinite(rawGb) && rawGb > 0 ? Math.round(rawGb * 10) / 10 : 4;

  if (totalRamGb >= 11.0) {
    return {
      tier: 'C',
      label: 'Tier C (12 GB+ RAM)',
      totalRamGb,
      minParamsB: 0.35,
      maxParamsB: 8.0,
      maxCtx: 8192,
      maxSlot1VramMb: 5600,
      allowConcurrentSlot2: true,
    };
  }
  if (totalRamGb >= 7.0) {
    return {
      tier: 'B',
      label: 'Tier B (8 GB RAM)',
      totalRamGb,
      minParamsB: 0.35,
      maxParamsB: 3.0,
      maxCtx: 4096,
      maxSlot1VramMb: 3200,
      allowConcurrentSlot2: false,
    };
  }
  return {
    tier: 'A',
    label: 'Tier A (4-6 GB RAM)',
    totalRamGb,
    minParamsB: 0.35,
    maxParamsB: 2.0,
    maxCtx: 2048,
    maxSlot1VramMb: 1800,
    allowConcurrentSlot2: false,
  };
}

export function detectBrowserRamTier(): RamTierProfile {
  const nav = typeof navigator !== 'undefined' ? (navigator as unknown as { deviceMemory?: number }) : undefined;
  const gb = typeof nav?.deviceMemory === 'number' && nav.deviceMemory > 0 ? nav.deviceMemory : 4;
  return detectRamTier(gb, 'gb');
}

export function evaluateCartridgeFit(
  cartridge: CartridgeManifest,
  profile: RamTierProfile,
): CartridgeFitEvaluation {
  const lockedCtx = Math.min(cartridge.recommended_ctx, profile.maxCtx);

  if (cartridge.min_ram_gb > profile.totalRamGb + 0.5) {
    return {
      fitsLocally: false,
      lockedCtx,
      recommendedAction: 'offload_to_pc',
      reason: `Cartridge requires ${cartridge.min_ram_gb} GB RAM but device is ${profile.label} (${profile.totalRamGb} GB).`,
    };
  }

  // Enforce VRAM ceiling across ALL slots (including orchestrator & micro_verifier, not just Slot 1!)
  if (cartridge.estimated_vram_mb > profile.maxSlot1VramMb) {
    return {
      fitsLocally: false,
      lockedCtx,
      recommendedAction: 'offload_to_pc',
      reason: `Estimated ${cartridge.estimated_vram_mb} MB exceeds ${profile.label} memory budget (${profile.maxSlot1VramMb} MB).`,
    };
  }

  if (cartridge.slot_type === 'heavy_worker' || cartridge.slot_type === 'media_worker') {
    if (typeof cartridge.params_billions === 'number' && cartridge.params_billions > profile.maxParamsB) {
      return {
        fitsLocally: false,
        lockedCtx,
        recommendedAction: 'offload_to_pc',
        reason: `Model (${cartridge.params_billions}B) exceeds ${profile.label} cap (${profile.maxParamsB}B).`,
      };
    }
  }

  if (cartridge.slot_type === 'micro_verifier' && !profile.allowConcurrentSlot2) {
    return {
      fitsLocally: true,
      lockedCtx,
      recommendedAction: 'unload_slot1_for_slot2',
      reason: `${profile.label} must unload Slot 1 before activating Slot 2 Micro-Verifier.`,
    };
  }

  return {
    fitsLocally: true,
    lockedCtx,
    recommendedAction: 'run_local',
    reason: `Fits cleanly in ${profile.label} with locked n_ctx=${lockedCtx}.`,
  };
}
