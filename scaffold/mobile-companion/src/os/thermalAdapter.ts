export type ThermalLevel = 'nominal' | 'light' | 'moderate' | 'severe' | 'unsupported';

export interface ThermalDirective {
  level: ThermalLevel;
  headroom: number | null;
  maxFps: 60 | 30 | 15;
  reduceBackgroundPolling: boolean;
  pause3DAndDropTo2DCard: boolean;
  throttleTokenBatchSize: number;
  offerPcOffload: boolean;
}

export const MIN_THERMAL_POLL_INTERVAL_MS = 10_000;

/**
 * Shared ADPF Thermal Headroom Stepper (Spec §3A):
 * - Enforces >= 10s poll cadence so Android `getThermalHeadroom(0)` never returns NaN.
 * - If first sample is 0 or NaN, marks Thermal API unsupported and skips polling.
 * - > 0.85 (Light):    Reduce background polling, cap UI at 30 FPS.
 * - > 0.95 (Moderate): Pause 2.5D/3D animations, drop UI to lightweight 2D card view.
 * - > 1.00 (Severe):   Throttle token batch size & offer to queue local job to Home PC.
 */
export class ThermalHeadroomController {
  private lastPollAtMs = -Infinity;
  private initialized = false;
  private supported = true;
  private directive: ThermalDirective = ThermalHeadroomController.nominal();
  private listeners = new Set<(d: ThermalDirective) => void>();

  public static nominal(): ThermalDirective {
    return {
      level: 'nominal',
      headroom: null,
      maxFps: 60,
      reduceBackgroundPolling: false,
      pause3DAndDropTo2DCard: false,
      throttleTokenBatchSize: 64,
      offerPcOffload: false,
    };
  }

  public get isSupported(): boolean {
    return this.supported;
  }

  public get current(): ThermalDirective {
    return this.directive;
  }

  public subscribe(fn: (d: ThermalDirective) => void): () => void {
    this.listeners.add(fn);
    return () => this.listeners.delete(fn);
  }

  /**
   * Polls `readHeadroom()` at most once every 10,000 ms.
   * Returns `polled: false` without invoking `readHeadroom` if called sooner or if unsupported.
   */
  public pollIfDue(
    readHeadroom: () => number,
    nowMs = Date.now(),
  ): { polled: boolean; directive: ThermalDirective } {
    if (!this.supported) {
      return { polled: false, directive: this.directive };
    }
    if (nowMs - this.lastPollAtMs < MIN_THERMAL_POLL_INTERVAL_MS) {
      return { polled: false, directive: this.directive };
    }
    this.lastPollAtMs = nowMs;
    const sample = readHeadroom();

    if (!this.initialized) {
      this.initialized = true;
      if (!Number.isFinite(sample) || sample <= 0) {
        this.supported = false;
        this.updateDirective({
          ...ThermalHeadroomController.nominal(),
          level: 'unsupported',
          headroom: null,
        });
        return { polled: true, directive: this.directive };
      }
    }

    if (!Number.isFinite(sample) || sample < 0) {
      return { polled: true, directive: this.directive };
    }

    this.updateDirective(ThermalHeadroomController.classify(sample));
    return { polled: true, directive: this.directive };
  }

  public applyNativeHeadroom(sample: number): ThermalDirective {
    if (!Number.isFinite(sample) || sample <= 0) {
      if (!this.initialized) {
        this.initialized = true;
        this.supported = false;
        this.updateDirective({ ...ThermalHeadroomController.nominal(), level: 'unsupported' });
      }
      return this.directive;
    }
    this.initialized = true;
    this.updateDirective(ThermalHeadroomController.classify(sample));
    return this.directive;
  }

  public static classify(headroom: number): ThermalDirective {
    if (headroom > 1.0) {
      return {
        level: 'severe',
        headroom,
        maxFps: 15,
        reduceBackgroundPolling: true,
        pause3DAndDropTo2DCard: true,
        throttleTokenBatchSize: 8,
        offerPcOffload: true,
      };
    }
    if (headroom > 0.95) {
      return {
        level: 'moderate',
        headroom,
        maxFps: 30,
        reduceBackgroundPolling: true,
        pause3DAndDropTo2DCard: true,
        throttleTokenBatchSize: 32,
        offerPcOffload: false,
      };
    }
    if (headroom > 0.85) {
      return {
        level: 'light',
        headroom,
        maxFps: 30,
        reduceBackgroundPolling: true,
        pause3DAndDropTo2DCard: false,
        throttleTokenBatchSize: 48,
        offerPcOffload: false,
      };
    }
    return {
      ...ThermalHeadroomController.nominal(),
      headroom,
    };
  }

  private updateDirective(next: ThermalDirective): void {
    const changed =
      next.level !== this.directive.level ||
      next.maxFps !== this.directive.maxFps ||
      next.pause3DAndDropTo2DCard !== this.directive.pause3DAndDropTo2DCard ||
      next.offerPcOffload !== this.directive.offerPcOffload;
    this.directive = next;
    if (changed) {
      for (const fn of this.listeners) fn(next);
    }
  }
}
