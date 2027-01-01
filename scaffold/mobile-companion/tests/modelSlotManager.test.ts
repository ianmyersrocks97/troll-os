import { describe, expect, it } from 'vitest';
import type { CartridgeManifest } from '../src/os/cartridge';
import { detectRamTier } from '../src/os/ramTier';
import { ModelSlotManager, type SlotBackend } from '../src/os/modelSlotManager';

const BASE_SHA = '1'.repeat(64);
const OTHER_SHA = '2'.repeat(64);

function createFakeBackend(): { backend: SlotBackend; ops: string[] } {
  const ops: string[] = [];
  const backend: SlotBackend = {
    async loadSlot(slot, c, ctx) {
      ops.push(`load:${slot}:${c.id}:${ctx}`);
    },
    async unloadSlot(slot) {
      ops.push(`unload:${slot}`);
    },
    async applyLora(slot, l) {
      ops.push(`lora_on:${slot}:${l.id}`);
    },
    async clearLora(slot) {
      ops.push(`lora_off:${slot}`);
    },
  };
  return { backend, ops };
}

const ORCHESTRATOR: CartridgeManifest = {
  schema_version: '1.0',
  id: 'slot0-orch-0.8b',
  name: 'Slot 0 Orchestrator',
  version: '1.0.0',
  slot_type: 'orchestrator',
  min_ram_gb: 4,
  estimated_vram_mb: 620,
  recommended_ctx: 4096,
  engine: 'llama_cpp',
  params_billions: 0.8,
  weights_url: 'https://192.168.1.10:8843/orch.gguf',
  system_prompt: 'Slot 0',
  tool_definitions: [],
  ui_skin_ref: 'default',
  thermal_fallback_mode: 'drop_3d',
  license: 'Apache-2.0',
};

const TEXT_BASE: CartridgeManifest = {
  schema_version: '1.0',
  id: 'slot1-qwen-3b',
  name: 'Qwen 3B Base',
  version: '1.0.0',
  slot_type: 'heavy_worker',
  min_ram_gb: 8,
  estimated_vram_mb: 2400,
  recommended_ctx: 4096,
  engine: 'llama_cpp',
  params_billions: 3.0,
  weights_sha256: BASE_SHA,
  weights_url: 'https://192.168.1.10:8843/qwen3b.gguf',
  system_prompt: 'Base',
  tool_definitions: [],
  ui_skin_ref: 'default',
  thermal_fallback_mode: 'throttle_batch',
  license: 'Apache-2.0',
};

const LORA_ZEUS: CartridgeManifest = {
  schema_version: '1.0',
  id: 'lora-zeus',
  name: 'Zeus LoRA',
  version: '1.0.0',
  slot_type: 'lora_persona',
  min_ram_gb: 8,
  estimated_vram_mb: 96,
  recommended_ctx: 4096,
  engine: 'llama_cpp',
  base_model_sha256: BASE_SHA,
  weights_url: 'https://192.168.1.10:8843/zeus.lora',
  system_prompt: 'Zeus',
  tool_definitions: [],
  ui_skin_ref: 'pantheon:zeus',
  thermal_fallback_mode: 'drop_3d',
  license: 'Apache-2.0',
};

const LORA_ATHENA: CartridgeManifest = {
  ...LORA_ZEUS,
  id: 'lora-athena',
  name: 'Athena LoRA',
};

const MEDIA_VLM: CartridgeManifest = {
  schema_version: '1.0',
  id: 'slot1-vlm-video',
  name: 'Video VLM',
  version: '1.0.0',
  slot_type: 'media_worker',
  min_ram_gb: 8,
  estimated_vram_mb: 2600,
  recommended_ctx: 2048,
  engine: 'litert',
  params_billions: 2.5,
  weights_url: 'https://192.168.1.10:8843/vlm.bin',
  system_prompt: 'Video',
  tool_definitions: [],
  ui_skin_ref: 'pantheon:lens',
  thermal_fallback_mode: 'queue_to_pc',
  license: 'Apache-2.0',
};

const VERIFIER: CartridgeManifest = {
  schema_version: '1.0',
  id: 'slot2-math-verifier',
  name: 'Math Verifier 1.0B',
  version: '1.0.0',
  slot_type: 'micro_verifier',
  min_ram_gb: 4,
  estimated_vram_mb: 750,
  recommended_ctx: 2048,
  engine: 'llama_cpp',
  params_billions: 1.0,
  weights_url: 'https://192.168.1.10:8843/math-1b.gguf',
  system_prompt: 'Audit math & code',
  tool_definitions: [],
  ui_skin_ref: 'default',
  thermal_fallback_mode: 'throttle_batch',
  license: 'Apache-2.0',
};

describe('Phase 2: 3-Slot ModelSlotManager lifecycle', () => {
  it('pins Slot 0, hot-swaps LoRA adapters without reloading Slot 1 base, and enforces full cross-modality unload', async () => {
    const { backend, ops } = createFakeBackend();
    const mgr = new ModelSlotManager(detectRamTier(8, 'gb'), backend);

    await mgr.loadOrchestrator(ORCHESTRATOR);
    await mgr.loadHeavyWorker(TEXT_BASE);
    await mgr.hotSwapLoraPersona(LORA_ZEUS);
    await mgr.hotSwapLoraPersona(LORA_ATHENA);

    // Base model loaded ONCE; LoRAs swapped cleanly without reloading multi-GB base
    expect(ops.filter((o) => o.startsWith('load:1:slot1-qwen-3b'))).toHaveLength(1);
    expect(mgr.snapshot().slot1?.activeLoraId).toBe('lora-athena');

    // Mismatched base_model_sha256 MUST fail
    await expect(
      mgr.hotSwapLoraPersona({ ...LORA_ZEUS, base_model_sha256: OTHER_SHA }),
    ).rejects.toThrow(/base_model_sha256 mismatch/);

    // Cross-modality switch to VLM MUST clear LoRA and unload text LLM BEFORE loading media engine
    const sw = await mgr.loadHeavyWorker(MEDIA_VLM);
    expect(sw.unloadedPrevious).toBe(true);
    expect(mgr.snapshot().slot0?.id).toBe('slot0-orch-0.8b'); // Slot 0 stayed pinned!
    expect(mgr.snapshot().slot1?.modality).toBe('media');
    const unloadIdx = ops.indexOf('unload:1');
    const loadVlmIdx = ops.indexOf('load:1:slot1-vlm-video:2048');
    expect(unloadIdx).toBeGreaterThan(-1);
    expect(unloadIdx).toBeLessThan(loadVlmIdx);
  });

  it('unloads Slot 1 before Slot 2 Micro-Verifier on Tier B (8 GB) and frees Slot 2 even on audit error', async () => {
    const { backend, ops } = createFakeBackend();
    const mgr8 = new ModelSlotManager(detectRamTier(8, 'gb'), backend);
    await mgr8.loadOrchestrator(ORCHESTRATOR);
    await mgr8.loadHeavyWorker(TEXT_BASE);

    const out = await mgr8.runWithMicroVerifier(VERIFIER, async (ctx) => ({ ok: true, ctx }));
    expect(out.unloadedSlot1ForRam).toBe(true);
    expect(out.result.ok).toBe(true);
    expect(mgr8.snapshot().slot2).toBeNull(); // Immediately freed
    expect(mgr8.snapshot().slot0?.id).toBe('slot0-orch-0.8b'); // Slot 0 never evicted
    expect(ops[ops.length - 1]).toBe('unload:2');

    // Even if audit throws, Slot 2 MUST still be unloaded
    await expect(
      mgr8.runWithMicroVerifier(VERIFIER, async () => {
        throw new Error('audit crash');
      }),
    ).rejects.toThrow('audit crash');
    expect(mgr8.snapshot().slot2).toBeNull();
  });

  it('keeps Slot 1 resident during Slot 2 audit on Tier C (12 GB+)', async () => {
    const { backend } = createFakeBackend();
    const mgr12 = new ModelSlotManager(detectRamTier(12, 'gb'), backend);
    await mgr12.loadOrchestrator(ORCHESTRATOR);
    await mgr12.loadHeavyWorker(TEXT_BASE);

    const out = await mgr12.runWithMicroVerifier(VERIFIER, async () => 'passed');
    expect(out.unloadedSlot1ForRam).toBe(false);
    expect(mgr12.snapshot().slot1?.id).toBe('slot1-qwen-3b');
    expect(mgr12.snapshot().slot2).toBeNull();
  });
});
