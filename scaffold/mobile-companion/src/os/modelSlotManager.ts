import type { CartridgeManifest } from './cartridge';
import { evaluateCartridgeFit, type RamTierProfile } from './ramTier';

export type SlotIndex = 0 | 1 | 2;

export interface SlotBackend {
  loadSlot(slot: SlotIndex, cartridge: CartridgeManifest, lockedCtx: number): Promise<void>;
  unloadSlot(slot: SlotIndex): Promise<void>;
  applyLora(slot: 1, lora: CartridgeManifest): Promise<void>;
  clearLora(slot: 1): Promise<void>;
}

export interface SlotStateSnapshot {
  slot0: { id: string; lockedCtx: number } | null;
  slot1: {
    id: string;
    modality: 'text' | 'media';
    lockedCtx: number;
    activeLoraId: string | null;
    weightsSha256: string | null;
  } | null;
  slot2: { id: string; lockedCtx: number } | null;
  totalEstimatedVramMb: number;
  lifecycleLog: string[];
}

/**
 * 3-Slot Local Memory Scheduler (Spec §4):
 * - Slot 0 (Pinned Orchestrator 0.35B-1B Q4): Resident in RAM; never evicted by Slot 1/2 swaps.
 * - Slot 1 (Exclusive Swappable Heavy Worker): Only ONE heavy worker in RAM at a time.
 *   * Text mode hot-swaps LoRA adapters after checking base_model_sha256 without reloading base weights.
 *   * Cross-modality switch (text <-> media/VLM) ALWAYS fully unloads the prior Slot 1 engine first.
 * - Slot 2 (On-Demand Micro-Verifier): On Tier A/B (low RAM), unloads Slot 1 first, runs audit,
 *   and ALWAYS frees Slot 2 immediately in `finally`.
 */
export class ModelSlotManager {
  private readonly profile: RamTierProfile;
  private readonly backend: SlotBackend;
  private slot0: { cartridge: CartridgeManifest; lockedCtx: number } | null = null;
  private slot1: {
    cartridge: CartridgeManifest;
    modality: 'text' | 'media';
    lockedCtx: number;
    activeLora: CartridgeManifest | null;
  } | null = null;
  private slot2: { cartridge: CartridgeManifest; lockedCtx: number } | null = null;
  private readonly log: string[] = [];
  private opChain: Promise<void> = Promise.resolve();

  constructor(profile: RamTierProfile, backend: SlotBackend) {
    this.profile = profile;
    this.backend = backend;
  }

  /** Serializes all slot mutations so concurrent Slot 1/2 loads can never violate exclusivity. */
  private withLock<T>(fn: () => Promise<T>): Promise<T> {
    const run = this.opChain.then(fn, fn);
    this.opChain = run.then(() => undefined, () => undefined);
    return run;
  }

  public loadOrchestrator(cartridge: CartridgeManifest): Promise<{ lockedCtx: number }> {
    return this.withLock(async () => {
      if (cartridge.slot_type !== 'orchestrator') {
        throw new Error(`Slot 0 requires slot_type="orchestrator" (got ${cartridge.slot_type})`);
      }
      if (typeof cartridge.params_billions === 'number' && cartridge.params_billions > 1.2) {
        throw new Error(`Slot 0 Pinned Orchestrator must be <= 1.2B Q4 (got ${cartridge.params_billions}B)`);
      }
      const fit = evaluateCartridgeFit(cartridge, this.profile);
      if (!fit.fitsLocally) throw new Error(fit.reason);

      if (this.slot0) {
        const prevId = this.slot0.cartridge.id;
        this.slot0 = null;
        await this.backend.unloadSlot(0);
        this.log.push(`unload:slot0:${prevId}`);
      }
      await this.backend.loadSlot(0, cartridge, fit.lockedCtx);
      this.slot0 = { cartridge, lockedCtx: fit.lockedCtx };
      this.log.push(`load:slot0:${cartridge.id}:ctx=${fit.lockedCtx}`);
      return { lockedCtx: fit.lockedCtx };
    });
  }

  public loadHeavyWorker(cartridge: CartridgeManifest): Promise<{ lockedCtx: number; unloadedPrevious: boolean }> {
    return this.withLock(async () => {
      if (cartridge.slot_type !== 'heavy_worker' && cartridge.slot_type !== 'media_worker') {
        throw new Error(`Slot 1 requires heavy_worker or media_worker (got ${cartridge.slot_type})`);
      }
      const fit = evaluateCartridgeFit(cartridge, this.profile);
      if (!fit.fitsLocally) {
        throw new Error(`Offload to Home PC required: ${fit.reason}`);
      }

      const nextModality: 'text' | 'media' = cartridge.slot_type === 'media_worker' ? 'media' : 'text';
      let unloadedPrevious = false;

      if (this.slot1) {
        await this.unloadSlot1Internal();
        unloadedPrevious = true;
      }

      await this.backend.loadSlot(1, cartridge, fit.lockedCtx);
      this.slot1 = { cartridge, modality: nextModality, lockedCtx: fit.lockedCtx, activeLora: null };
      this.log.push(`load:slot1:${cartridge.id}:modality=${nextModality}:ctx=${fit.lockedCtx}`);
      return { lockedCtx: fit.lockedCtx, unloadedPrevious };
    });
  }

  public hotSwapLoraPersona(lora: CartridgeManifest): Promise<void> {
    return this.withLock(async () => {
      if (lora.slot_type !== 'lora_persona') {
        throw new Error(`Expected slot_type="lora_persona" (got ${lora.slot_type})`);
      }
      if (!this.slot1 || this.slot1.modality !== 'text') {
        throw new Error('Cannot hot-swap LoRA: no text reasoning base LLM is loaded in Slot 1');
      }
      const baseSha = this.slot1.cartridge.weights_sha256;
      if (!lora.base_model_sha256 || !baseSha || lora.base_model_sha256 !== baseSha) {
        throw new Error(
          `LoRA base_model_sha256 mismatch: expected active Slot 1 base ${baseSha ?? 'none'}, got ${lora.base_model_sha256 ?? 'none'}`,
        );
      }

      if (this.slot1.activeLora) {
        const prevLoraId = this.slot1.activeLora.id;
        this.slot1.activeLora = null;
        await this.backend.clearLora(1);
        this.log.push(`clear_lora:slot1:${prevLoraId}`);
      }
      await this.backend.applyLora(1, lora);
      this.slot1.activeLora = lora;
      this.log.push(`apply_lora:slot1:${lora.id}`);
    });
  }

  public unloadHeavyWorker(): Promise<void> {
    return this.withLock(() => this.unloadSlot1Internal());
  }

  private async unloadSlot1Internal(): Promise<void> {
    if (!this.slot1) return;
    const prev = this.slot1;
    this.slot1 = null;
    if (prev.activeLora) {
      await this.backend.clearLora(1);
      this.log.push(`clear_lora:slot1:${prev.activeLora.id}`);
    }
    await this.backend.unloadSlot(1);
    this.log.push(`unload:slot1:${prev.cartridge.id}:modality=${prev.modality}`);
  }

  public runWithMicroVerifier<T>(
    verifier: CartridgeManifest,
    auditFn: (lockedCtx: number) => Promise<T>,
  ): Promise<{ result: T; unloadedSlot1ForRam: boolean }> {
    return this.withLock(async () => {
      if (verifier.slot_type !== 'micro_verifier') {
        throw new Error(`Slot 2 requires slot_type="micro_verifier" (got ${verifier.slot_type})`);
      }
      const fit = evaluateCartridgeFit(verifier, this.profile);
      if (!fit.fitsLocally) {
        throw new Error(`Verifier cannot fit locally: ${fit.reason}`);
      }

      let unloadedSlot1ForRam = false;
      if (fit.recommendedAction === 'unload_slot1_for_slot2' && this.slot1) {
        await this.unloadSlot1Internal();
        unloadedSlot1ForRam = true;
      }

      await this.backend.loadSlot(2, verifier, fit.lockedCtx);
      this.slot2 = { cartridge: verifier, lockedCtx: fit.lockedCtx };
      this.log.push(`load:slot2:${verifier.id}:ctx=${fit.lockedCtx}`);

      try {
        const result = await auditFn(fit.lockedCtx);
        return { result, unloadedSlot1ForRam };
      } finally {
        await this.backend.unloadSlot(2);
        this.log.push(`unload:slot2:${verifier.id}`);
        this.slot2 = null;
      }
    });
  }

  public snapshot(): SlotStateSnapshot {
    const vram =
      (this.slot0?.cartridge.estimated_vram_mb ?? 0) +
      (this.slot1?.cartridge.estimated_vram_mb ?? 0) +
      (this.slot1?.activeLora?.estimated_vram_mb ?? 0) +
      (this.slot2?.cartridge.estimated_vram_mb ?? 0);

    return {
      slot0: this.slot0 ? { id: this.slot0.cartridge.id, lockedCtx: this.slot0.lockedCtx } : null,
      slot1: this.slot1
        ? {
            id: this.slot1.cartridge.id,
            modality: this.slot1.modality,
            lockedCtx: this.slot1.lockedCtx,
            activeLoraId: this.slot1.activeLora?.id ?? null,
            weightsSha256: this.slot1.cartridge.weights_sha256 ?? null,
          }
        : null,
      slot2: this.slot2 ? { id: this.slot2.cartridge.id, lockedCtx: this.slot2.lockedCtx } : null,
      totalEstimatedVramMb: vram,
      lifecycleLog: [...this.log],
    };
  }
}
