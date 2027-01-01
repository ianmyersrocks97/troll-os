import { describe, expect, it } from 'vitest';
import { MIN_THERMAL_POLL_INTERVAL_MS, ThermalHeadroomController } from '../src/os/thermalAdapter';
import { isNeverKillPackage, ShizukuTurboPolicy } from '../src/os/shizukuPolicy';

describe('Phase 3: ADPF Thermal Headroom Stepper & Opt-In Shizuku Turbo Safety', () => {
  it('enforces >=10s thermal poll throttle and classifies 0.85 / 0.95 / 1.0 ladder accurately', () => {
    const ctrl = new ThermalHeadroomController();
    let reads = 0;

    // Poll 1 at t=10_000 -> Light (>0.85)
    const r1 = ctrl.pollIfDue(() => {
      reads++;
      return 0.88;
    }, 10_000);
    expect(r1.polled).toBe(true);
    expect(r1.directive.level).toBe('light');
    expect(r1.directive.maxFps).toBe(30);
    expect(r1.directive.pause3DAndDropTo2DCard).toBe(false);

    // Calling again 4s later MUST NOT invoke getThermalHeadroom
    const rEarly = ctrl.pollIfDue(() => {
      reads++;
      return 0.99;
    }, 14_000);
    expect(rEarly.polled).toBe(false);
    expect(reads).toBe(1);

    // Poll 2 at t=20_000 -> Moderate (>0.95) drops 2.5D/3D to 2D card
    const r2 = ctrl.pollIfDue(() => {
      reads++;
      return 0.97;
    }, 10_000 + MIN_THERMAL_POLL_INTERVAL_MS);
    expect(r2.polled).toBe(true);
    expect(r2.directive.level).toBe('moderate');
    expect(r2.directive.pause3DAndDropTo2DCard).toBe(true);
    expect(r2.directive.offerPcOffload).toBe(false);

    // Poll 3 at t=30_000 -> Severe (>1.0) throttles batch size and offers Home PC offload
    const r3 = ctrl.pollIfDue(() => {
      reads++;
      return 1.04;
    }, 10_000 + MIN_THERMAL_POLL_INTERVAL_MS * 2);
    expect(r3.polled).toBe(true);
    expect(r3.directive.level).toBe('severe');
    expect(r3.directive.offerPcOffload).toBe(true);
    expect(r3.directive.throttleTokenBatchSize).toBeLessThanOrEqual(8);
  });

  it('marks Thermal API unsupported if initial sample returns 0 or NaN and stops polling', () => {
    const ctrlZero = new ThermalHeadroomController();
    let reads = 0;
    const res = ctrlZero.pollIfDue(() => {
      reads++;
      return 0;
    }, 10_000);
    expect(res.directive.level).toBe('unsupported');
    expect(ctrlZero.isSupported).toBe(false);

    // Subsequent polls after 20s must be skipped
    const next = ctrlZero.pollIfDue(() => {
      reads++;
      return 0.99;
    }, 40_000);
    expect(next.polled).toBe(false);
    expect(reads).toBe(1);

    const ctrlNan = new ThermalHeadroomController();
    expect(ctrlNan.pollIfDue(() => Number.NaN, 10_000).directive.level).toBe('unsupported');
  });

  it('keeps Shizuku disabled by default, protects Never-Kill packages, blocks shell injection, and falls back gracefully on disconnect', async () => {
    const policy = new ShizukuTurboPolicy();
    expect(policy.isEnabled).toBe(false);

    const killed: string[] = [];
    const exec = {
      pingBinder: () => true,
      hasPermission: () => true,
      async forceStopPackage(pkg: string) {
        killed.push(pkg);
      },
    };

    // Off by default -> ADPF fallback
    const offRes = await policy.reclaimBeforeHeavySlot(exec);
    expect(offRes.mode).toBe('adpf_fallback');
    expect(killed).toHaveLength(0);

    // Opt-in enabled: attempts to kill games/browsers + protected packages + injection string
    policy.setEnabled(true);
    policy.setTargetPackages([
      'com.heavy.game',
      'com.android.chrome',
      'com.android.systemui',
      'com.android.settings',
      'moe.shizuku.privileged.api',
      'com.google.android.deskclock',
      'dev.hexgenie.trollie.mobile',
      'com.tailscale.ipn',
      'com.google.android.dialer',
      'com.custom.home',
      'com.evil; rm -rf /',
    ]);

    const onRes = await policy.reclaimBeforeHeavySlot(exec, ['com.custom.home']);
    expect(onRes.mode).toBe('shizuku_turbo');
    expect(onRes.stoppedPackages).toEqual(['com.heavy.game', 'com.android.chrome']);
    expect(onRes.skippedProtected).toContain('com.android.systemui');
    expect(onRes.skippedProtected).toContain('com.android.settings');
    expect(onRes.skippedProtected).toContain('moe.shizuku.privileged.api');
    expect(onRes.skippedProtected).toContain('com.google.android.deskclock');
    expect(onRes.skippedProtected).toContain('dev.hexgenie.trollie.mobile');
    expect(onRes.skippedProtected).toContain('com.tailscale.ipn');
    expect(onRes.skippedProtected).toContain('com.google.android.dialer');
    expect(onRes.skippedProtected).toContain('com.custom.home');
    expect(onRes.skippedInvalid).toEqual(['com.evil; rm -rf /']);
    expect(isNeverKillPackage('com.google.android.apps.nexuslauncher')).toBe(true);

    // Wireless ADB disconnect mid-call -> silent graceful fallback to ADPF without throwing
    const disconnectedExec = {
      pingBinder: () => true,
      hasPermission: () => true,
      async forceStopPackage() {
        throw new Error('Binder dead: Wireless ADB disconnected after screen-off');
      },
    };
    const fb = await policy.reclaimBeforeHeavySlot(disconnectedExec);
    expect(fb.mode).toBe('adpf_fallback');
    expect(fb.fallbackReason).toContain('ADPF');
  });
});
