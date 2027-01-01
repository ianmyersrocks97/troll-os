/**
 * Opt-in "Turbo / Shizuku Mode" Safety Policy (Spec §3B).
 * - Disabled by default; hidden behind a Power User / Sideload toggle.
 * - NO blind `am kill-all`. Only stops user-selected heavy apps NOT on the hardcoded Never-Kill Safety List.
 * - Gracefully falls back to standard ADPF mode if Wireless ADB / UserService disconnects.
 */

export const NEVER_KILL_PACKAGES: ReadonlySet<string> = new Set([
  // Trollie itself
  'dev.hexgenie.trollie.mobile',
  'com.hexgenie.phonegenie',
  // Sovereign VPN / Home PC STOP transport (killing Tailscale would sever emergency STOP!)
  'com.tailscale.ipn',
  'com.wireguard.android',
  // SystemUI, Settings, Shizuku, Telecom/Dialer, Bluetooth, Play Services
  'com.android.systemui',
  'com.android.settings',
  'moe.shizuku.privileged.api',
  'com.android.phone',
  'com.android.server.telecom',
  'com.android.dialer',
  'com.google.android.dialer',
  'com.android.bluetooth',
  'com.google.android.gms',
  'com.google.android.inputmethod.latin',
  // Common launchers
  'com.google.android.apps.nexuslauncher',
  'com.android.launcher3',
  'com.sec.android.app.launcher',
  'com.miui.home',
  'com.oneplus.launcher',
  'com.teslacoilsw.launcher',
  // Alarm & clock apps
  'com.google.android.deskclock',
  'com.android.deskclock',
  'com.sec.android.app.clockpackage',
  'com.oneplus.deskclock',
]);

const NEVER_KILL_SUBSTRINGS = [
  'launcher',
  'systemui',
  'deskclock',
  'clockpackage',
  'shizuku',
  'alarm',
  'tailscale',
  'dialer',
  'telecom',
  'inputmethod',
  'keyboard',
  'bluetooth',
];
const SAFE_ANDROID_PKG_RE = /^[a-zA-Z][a-zA-Z0-9_]*(?:\.[a-zA-Z][a-zA-Z0-9_]*)+$/;

export interface ShizukuExecutor {
  pingBinder(): boolean;
  hasPermission(): boolean;
  forceStopPackage(pkg: string): Promise<void>;
}

export interface ShizukuReclaimReport {
  mode: 'shizuku_turbo' | 'adpf_fallback';
  stoppedPackages: string[];
  skippedProtected: string[];
  skippedInvalid: string[];
  fallbackReason?: string;
}

export function isNeverKillPackage(pkg: string, dynamicHomeLaunchers: readonly string[] = []): boolean {
  const clean = pkg.trim().toLowerCase();
  if (!clean) return true;
  if (NEVER_KILL_PACKAGES.has(clean)) return true;
  if (dynamicHomeLaunchers.some((h) => h.trim().toLowerCase() === clean)) return true;
  return NEVER_KILL_SUBSTRINGS.some((sub) => clean.includes(sub));
}

export function isValidAndroidPackageName(pkg: string): boolean {
  return SAFE_ANDROID_PKG_RE.test(pkg.trim());
}

export class ShizukuTurboPolicy {
  private enabled = false;
  private targetPackages = new Set<string>();

  public get isEnabled(): boolean {
    return this.enabled;
  }

  public setEnabled(on: boolean): void {
    this.enabled = on;
  }

  public setTargetPackages(packages: readonly string[]): void {
    this.targetPackages = new Set(packages.map((p) => p.trim()).filter(Boolean));
  }

  public getTargetPackages(): string[] {
    return [...this.targetPackages];
  }

  public async reclaimBeforeHeavySlot(
    executor: ShizukuExecutor,
    dynamicHomeLaunchers: readonly string[] = [],
  ): Promise<ShizukuReclaimReport> {
    if (!this.enabled) {
      return {
        mode: 'adpf_fallback',
        stoppedPackages: [],
        skippedProtected: [],
        skippedInvalid: [],
        fallbackReason: 'Shizuku Turbo Mode is disabled by default (opt-in power-user toggle off).',
      };
    }

    const stoppedPackages: string[] = [];
    const skippedProtected: string[] = [];
    const skippedInvalid: string[] = [];

    try {
      if (!executor.pingBinder() || !executor.hasPermission()) {
        return {
          mode: 'adpf_fallback',
          stoppedPackages,
          skippedProtected,
          skippedInvalid,
          fallbackReason: 'Shizuku binder unavailable or permission not granted; falling back to ADPF.',
        };
      }

      for (const pkg of this.targetPackages) {
        if (!isValidAndroidPackageName(pkg)) {
          skippedInvalid.push(pkg);
          continue;
        }
        if (isNeverKillPackage(pkg, dynamicHomeLaunchers)) {
          skippedProtected.push(pkg);
          continue;
        }
        await executor.forceStopPackage(pkg);
        stoppedPackages.push(pkg);
      }

      return {
        mode: 'shizuku_turbo',
        stoppedPackages,
        skippedProtected,
        skippedInvalid,
      };
    } catch (err) {
      // Preserve any packages already stopped before Wireless ADB disconnected!
      return {
        mode: 'adpf_fallback',
        stoppedPackages,
        skippedProtected,
        skippedInvalid,
        fallbackReason: `Shizuku disconnected (${String((err as Error)?.message ?? err)}); fell back silently to ADPF.`,
      };
    }
  }
}
