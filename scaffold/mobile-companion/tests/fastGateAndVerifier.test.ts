import { describe, expect, it } from 'vitest';
import { FastDecisionGate } from '../src/os/fastDecisionGate';
import {
  evaluateSafeArithmetic,
  MicroVerifierLoop,
  needsMicroVerification,
  runDeterministicAudit,
} from '../src/os/microVerifier';
import { ModelSlotManager, type SlotBackend } from '../src/os/modelSlotManager';
import { detectRamTier } from '../src/os/ramTier';
import type { CartridgeManifest } from '../src/os/cartridge';

const VERIFIER_CART: CartridgeManifest = {
  schema_version: '1.0',
  id: 'slot2-math-code-verifier',
  name: 'Slot 2 Verifier 1.0B',
  version: '1.0.0',
  slot_type: 'micro_verifier',
  min_ram_gb: 4,
  estimated_vram_mb: 720,
  recommended_ctx: 2048,
  engine: 'llama_cpp',
  params_billions: 1.0,
  weights_url: 'https://192.168.1.10:8843/verifier.gguf',
  system_prompt: 'Verify math/code',
  tool_definitions: [],
  ui_skin_ref: 'default',
  thermal_fallback_mode: 'throttle_batch',
  license: 'Apache-2.0',
};

const HEAVY_CART: CartridgeManifest = {
  schema_version: '1.0',
  id: 'slot1-coder-3b',
  name: 'Slot 1 Coder 3B',
  version: '1.0.0',
  slot_type: 'heavy_worker',
  min_ram_gb: 8,
  estimated_vram_mb: 2400,
  recommended_ctx: 4096,
  engine: 'llama_cpp',
  params_billions: 3.0,
  weights_url: 'https://192.168.1.10:8843/coder3b.gguf',
  system_prompt: 'Code',
  tool_definitions: [],
  ui_skin_ref: 'default',
  thermal_fallback_mode: 'throttle_batch',
  license: 'Apache-2.0',
};

describe('Phase 4: Layer 0 Fast Decision Gate & Slot 2 Micro-Verifier Loop', () => {
  it('routes gestures, STOP, false positives, and native tools in <100ms without waking any LLM', () => {
    const gate = new FastDecisionGate({
      modelName: 'trollie-intent-tiny.onnx',
      modelSizeMb: 18,
      classify: (t) => ({
        intent: t.includes('weather') ? 'native_tool' : 'slot0_orchestrator',
        confidence: 0.91,
        toolName: t.includes('weather') ? 'local_weather' : undefined,
      }),
    });

    // Rejects oversized ONNX classifier (>50 MB)
    expect(
      () =>
        new FastDecisionGate({
          modelName: 'too-big.onnx',
          modelSizeMb: 64,
          classify: () => ({ intent: 'slot0_orchestrator', confidence: 0.9 }),
        }),
    ).toThrow(/50 MB/);

    // Gesture & simple native tools NEVER wake an LLM
    const g = gate.triage({ gesture: 'long_press' });
    expect(g.wokeLlm).toBe(false);
    expect(g.nativeTool?.name).toBe('open_radial_menu');
    expect(g.latencyMs).toBeLessThan(100);

    const morph = gate.triage({ text: 'Hey Trollie turn into a dragon', requireWakeWord: true });
    expect(morph.route).toBe('native_tool');
    expect(morph.wokeLlm).toBe(false);
    expect(morph.nativeTool).toEqual({ name: 'trollie_morph_shape', args: { target: 'dragon' } });

    // Ambient speech without wake word is blocked
    const ambient = gate.triage({ text: 'what time is it', requireWakeWord: true });
    expect(ambient.route).toBe('false_positive_block');
    expect(ambient.wokeLlm).toBe(false);

    // STOP always breaks through even when requireWakeWord is true
    const stop = gate.triage({ text: 'stop everything', requireWakeWord: true });
    expect(stop.route).toBe('stop');
    expect(stop.wokeLlm).toBe(false);

    // Casual "I want to become a doctor" MUST NOT trigger a morph
    expect(gate.triage({ text: 'I want to become a doctor' }).route).toBe('slot0_orchestrator');

    // Heavy GPU work routes to PC offload; complex code routes to Slot 1
    expect(gate.triage({ text: 'render video of Trollie dancing' }).route).toBe('pc_offload');
    expect(gate.triage({ text: 'write a function to parse protobuf' }).route).toBe('slot1_heavy_worker');

    // Tiny ONNX classifier handles custom native tool intent
    const wx = gate.triage({ text: 'check weather forecast' });
    expect(wx.source).toBe('tiny_onnx_classifier');
    expect(wx.nativeTool?.name).toBe('local_weather');
    expect(wx.wokeLlm).toBe(false);
  });

  it('catches math errors & unbalanced code deterministically and frees Slot 2 RAM immediately after audit', async () => {
    expect(evaluateSafeArithmetic('(12 + 8) * 3 - 5')).toBe(55);
    expect(evaluateSafeArithmetic('process.exit(1)')).toBeNull(); // Zero eval injection!

    // Rounding tolerance (10 / 3 = 3.33) & exponentiation (2^3 + 1 = 9) are not falsely flagged
    expect(runDeterministicAudit('Approx: 10 / 3 = 3.33 and 2^3 + 1 = 9')).toEqual([]);

    const badOutput = 'Calculation: (12 + 8) * 3 = 70\n```ts\nfunction f(x) { return (x + 1; }\n```';
    expect(needsMicroVerification(badOutput)).toBe(true);
    const det = runDeterministicAudit(badOutput);
    expect(det.map((f) => f.kind)).toEqual(['math_mismatch', 'syntax_unbalanced_delimiters']);

    const ops: string[] = [];
    const backend: SlotBackend = {
      async loadSlot(slot, c) { ops.push(`load:${slot}:${c.id}`); },
      async unloadSlot(slot) { ops.push(`unload:${slot}`); },
      async applyLora() {},
      async clearLora() {},
    };
    const slots = new ModelSlotManager(detectRamTier(8, 'gb'), backend);
    await slots.loadHeavyWorker(HEAVY_CART);

    const loop = new MicroVerifierLoop(slots, VERIFIER_CART);
    const report = await loop.auditSlot1Output(badOutput, async (_out, findings) => ({
      passed: findings.length === 0,
      notes: ['Fixed arithmetic to 60 and closed paren.'],
      correctedOutput: 'Calculation: (12 + 8) * 3 = 60\n```ts\nfunction f(x) { return (x + 1); }\n```',
    }));

    expect(report.triggered).toBe(true);
    expect(report.passed).toBe(false);
    expect(report.unloadedSlot1ForRam).toBe(true);
    expect(report.slot2Freed).toBe(true);
    expect(report.finalOutput).toContain('= 60');
    expect(ops[ops.length - 1]).toBe('unload:2');
  });
});
