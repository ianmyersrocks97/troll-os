import { describe, expect, it } from 'vitest';
import { readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';

const IOS_ROOT = join(process.cwd(), 'ios-shell');
const IOS_SRC = join(IOS_ROOT, 'Sources', 'TrollieMobileOS');

describe('Phase 5: Tier 3 Native iOS Thin Shell contract & zero-Shizuku guardrail', () => {
  it('ports shared CartridgeManifest, SovereignSyncClient, IOSMemoryGuard, and MetalModelSlotManager', () => {
    const files = readdirSync(IOS_SRC).sort();
    expect(files).toEqual([
      'CartridgeManifest.swift',
      'IOSMemoryGuard.swift',
      'MetalModelSlotManager.swift',
      'SovereignSyncClient.swift',
    ]);

    const cartridgeSwift = readFileSync(join(IOS_SRC, 'CartridgeManifest.swift'), 'utf8');
    for (const key of [
      'schema_version',
      'slot_type',
      'min_ram_gb',
      'estimated_vram_mb',
      'recommended_ctx',
      'base_model_sha256',
      'weights_url',
      'system_prompt',
      'tool_definitions',
      'ui_skin_ref',
      'thermal_fallback_mode',
    ]) {
      expect(cartridgeSwift).toContain(`"${key}"`);
    }

    const memSwift = readFileSync(join(IOS_SRC, 'IOSMemoryGuard.swift'), 'utf8');
    expect(memSwift).toContain('0.55');
    expect(memSwift).toContain('os_proc_available_memory');

    const syncSwift = readFileSync(join(IOS_SRC, 'SovereignSyncClient.swift'), 'utf8');
    expect(syncSwift).toContain('_trollos._tcp');
    expect(syncSwift).toContain('api/v4/sync/catalog');

    // R4-12: Swift host validator must check rawParts.count == 4 & 0...255 so 10.0.0.1.evil.com is rejected
    expect(cartridgeSwift).toContain('rawParts.count == 4');
    expect(cartridgeSwift).toContain('(0...255).contains');
  });

  it('strictly omits ALL Shizuku / Android process-killing code from ios-shell', () => {
    const allFiles = [
      join(IOS_ROOT, 'Package.swift'),
      ...readdirSync(IOS_SRC).map((f) => join(IOS_SRC, f)),
      join(IOS_ROOT, 'Tests', 'TrollieMobileOSTests', 'TrollieMobileOSTests.swift'),
    ];
    for (const file of allFiles) {
      const content = readFileSync(file, 'utf8');
      expect(content).not.toMatch(/\bshizuku\b|\bforceStopPackage\b|\bam\s+force-stop\b|\bam\s+kill(?:-all)?\b/i);
    }
  });
});
