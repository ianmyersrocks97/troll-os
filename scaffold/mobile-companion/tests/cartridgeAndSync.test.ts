import { describe, expect, it } from 'vitest';
import { validateCartridgeManifest, type CartridgeManifest } from '../src/os/cartridge';
import { detectRamTier, evaluateCartridgeFit } from '../src/os/ramTier';
import { canRunCartridgeInPwa, evaluatePwaGuardrails } from '../src/os/pwaGuardrails';
import { SovereignSyncClient } from '../src/os/sovereignSync';

const VALID_SHA = 'a'.repeat(64);

function makeCartridge(overrides: Partial<CartridgeManifest> = {}): CartridgeManifest {
  return {
    schema_version: '1.0',
    id: 'trollie-orchestrator-q4',
    name: 'Trollie Pinned Orchestrator 0.8B',
    version: '1.0.0',
    slot_type: 'orchestrator',
    min_ram_gb: 4,
    estimated_vram_mb: 680,
    recommended_ctx: 4096,
    engine: 'llama_cpp',
    params_billions: 0.8,
    quantization: 'Q4_K_M',
    weights_url: 'https://192.168.1.42:8843/weights/trollie-0.8b-q4.gguf',
    system_prompt: 'You are Trollie, Slot 0 orchestrator.',
    tool_definitions: [{ name: 'dispatch_pc_job', description: 'Queue job to Home PC' }],
    ui_skin_ref: 'pantheon:default',
    thermal_fallback_mode: 'drop_3d',
    license: 'Apache-2.0',
    ...overrides,
  };
}

describe('Phase 1: Cartridge schema, RAM auto-tiers, PWA guardrails & Sovereign Sync', () => {
  it('validates cartridge.json schema, enforces base_model_sha256 for lora_persona & license isolation for GPL/AGPL', () => {
    expect(validateCartridgeManifest(makeCartridge()).valid).toBe(true);

    // lora_persona MUST have base_model_sha256
    const badLora = makeCartridge({ slot_type: 'lora_persona', base_model_sha256: undefined });
    expect(validateCartridgeManifest(badLora).valid).toBe(false);
    const goodLora = makeCartridge({ slot_type: 'lora_persona', base_model_sha256: VALID_SHA });
    expect(validateCartridgeManifest(goodLora).valid).toBe(true);

    // Non-local/non-HF SaaS URLs are refused
    const badUrl = makeCartridge({ weights_url: 'https://paid-saas.example.com/model.gguf' });
    expect(validateCartridgeManifest(badUrl).valid).toBe(false);
    const hfUrl = makeCartridge({ weights_url: 'https://huggingface.co/TrollOS/qwen-q4/resolve/main/m.gguf' });
    expect(validateCartridgeManifest(hfUrl).valid).toBe(true);

    // R4-6 / R5 High: All GPL/AGPL variants and missing license MUST fail in-process
    for (const badLic of [
      'GPLv3',
      'AGPLv3',
      'GPL3',
      'GNU General Public License v3',
      'GNU GPL, version 2',
      'GPL/MIT',
      '(GPL)',
      'GPL+',
      'General Public License v3',
      '',
    ]) {
      expect(
        validateCartridgeManifest(makeCartridge({ license: badLic, license_isolation: 'in_process' })).valid,
        badLic,
      ).toBe(false);
    }
    const goodGpl = makeCartridge({ license: 'AGPLv3', license_isolation: 'local_port' });
    expect(validateCartridgeManifest(goodGpl).valid).toBe(true);

    // Reject unknown properties and out-of-range params_billions
    expect(validateCartridgeManifest({ ...makeCartridge(), sneaky_extra: 1 }).valid).toBe(false);
    expect(validateCartridgeManifest(makeCartridge({ params_billions: 9999 })).valid).toBe(false);
  });

  it('classifies hardware RAM into Tiers A/B/C and locks n_ctx and Slot 2 concurrency', () => {
    const tierA = detectRamTier(6, 'gb');
    expect(tierA.tier).toBe('A');
    expect(tierA.maxCtx).toBe(2048);
    expect(tierA.allowConcurrentSlot2).toBe(false);

    const tierB = detectRamTier(8 * 1024 ** 3, 'bytes');
    expect(tierB.tier).toBe('B');
    expect(tierB.maxCtx).toBe(4096);

    const tierC = detectRamTier(12, 'gb');
    expect(tierC.tier).toBe('C');
    expect(tierC.maxCtx).toBeGreaterThanOrEqual(4096);
    expect(tierC.allowConcurrentSlot2).toBe(true);

    const heavy4B = makeCartridge({
      id: 'heavy-4b',
      slot_type: 'heavy_worker',
      min_ram_gb: 8,
      estimated_vram_mb: 3600,
      params_billions: 4.0,
      recommended_ctx: 8192,
    });
    expect(evaluateCartridgeFit(heavy4B, tierA).recommendedAction).toBe('offload_to_pc');
    const fitC = evaluateCartridgeFit(heavy4B, tierC);
    expect(fitC.fitsLocally).toBe(true);
    expect(fitC.lockedCtx).toBe(8192);

    const verifier = makeCartridge({ slot_type: 'micro_verifier', estimated_vram_mb: 700, min_ram_gb: 4 });
    expect(evaluateCartridgeFit(verifier, tierA).recommendedAction).toBe('unload_slot1_for_slot2');
    expect(evaluateCartridgeFit(verifier, tierC).recommendedAction).toBe('run_local');
  });

  it('enforces Tier 1 PWA WebGPU 0.35B-1.5B Q4 cap and iOS Safari Jetsam / 7-day eviction guardrails', () => {
    const iosReport = evaluatePwaGuardrails({
      userAgent: 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_2 like Mac OS X) AppleWebKit/605.1.15 Safari/604.1',
      hasWebGpu: true,
      isStandalonePwa: false,
      persistedStorage: false,
      daysSinceLastActive: 7,
    });
    expect(iosReport.isIosSafari).toBe(true);
    expect(iosReport.dirtyMemoryCapMb).toBeLessThanOrEqual(1536);
    expect(iosReport.allowMultiSlotSwap).toBe(false);
    expect(iosReport.jetsamWarning).toBeTruthy();
    expect(iosReport.storageEvictionWarning).toContain('7 idle days');

    const smallWebGpu = makeCartridge({
      engine: 'webgpu',
      slot_type: 'orchestrator',
      params_billions: 1.5,
      quantization: 'Q4_K_M',
      estimated_vram_mb: 980,
    });
    expect(canRunCartridgeInPwa(smallWebGpu, iosReport).allowed).toBe(true);

    const tooLargeWebGpu = makeCartridge({
      engine: 'webgpu',
      slot_type: 'orchestrator',
      params_billions: 3.0,
      quantization: 'Q4_K_M',
      estimated_vram_mb: 1400,
    });
    expect(canRunCartridgeInPwa(tooLargeWebGpu, iosReport).allowed).toBe(false);

    const heavyMultiSlot = makeCartridge({ engine: 'webgpu', slot_type: 'heavy_worker', params_billions: 1.2 });
    expect(canRunCartridgeInPwa(heavyMultiSlot, iosReport).allowed).toBe(false);
  });

  it('discovers LAN mDNS first and falls back automatically to Tailscale IP', async () => {
    const sync = new SovereignSyncClient({
      bearerToken: 'tok-1',
      deviceId: 'pixel-9',
      tailscaleFallbackUrl: 'https://100.88.12.5:8843',
    });

    const probed: string[] = [];
    const found = await sync.discoverBestEndpoint(
      [{ kind: 'mdns_lan', baseUrl: 'https://192.168.1.99:8843', hostName: 'home-pc.local', port: 8843 }],
      async (url) => {
        probed.push(url);
        return url.includes('100.88.12.5');
      },
    );
    expect(probed).toEqual(['https://192.168.1.99:8843', 'https://100.88.12.5:8843']);
    expect(found?.kind).toBe('tailscale');
    expect(sync.resolvedBaseUrl).toBe('https://100.88.12.5:8843');
  });
});
