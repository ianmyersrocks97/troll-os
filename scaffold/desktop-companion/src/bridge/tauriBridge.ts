import type { CoordinatorStatus, CursorSample, RuntimeConfig, WindowLedge } from "../types";

export interface TrollyBridgeCallbacks {
  onCursor: (sample: CursorSample) => void;
  onLedges: (ledges: WindowLedge[]) => void;
  onKeystrokePulse: (intensity: number) => void;
  onConfig: (config: RuntimeConfig) => void;
  onCenterRequested: () => void;
  onScreenResize: (width: number, height: number) => void;
  onCoordinatorStatus?: (status: CoordinatorStatus) => void;
}

export function isTauriRuntime(): boolean {
  return typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;
}

/**
 * Clean Tauri v2 IPC bridge with a zero-dependency browser dev fallback.
 * Manages selective OS click-through, OS window ledges, global cursor tracking,
 * privacy-safe keystroke cadence pulses, and tray configuration updates.
 */
export class TrollyBridge {
  private ignoringCursor: boolean | null = null;
  private invokeFn: ((cmd: string, args?: Record<string, unknown>) => Promise<unknown>) | null =
    null;
  private unlisteners: Array<() => void> = [];

  public async connect(callbacks: TrollyBridgeCallbacks): Promise<RuntimeConfig> {
    if (!isTauriRuntime()) {
      return {
        calmMode: false,
        sleeping: false,
        mischiefEnabled: false,
        keystrokeCadenceEnabled: true,
        moodPreset: "ocean",
      };
    }

    const [{ invoke }, { listen }] = await Promise.all([
      import("@tauri-apps/api/core"),
      import("@tauri-apps/api/event"),
    ]);

    this.invokeFn = invoke;

    const u1 = await listen<CursorSample>("trolly://cursor", (e) => {
      callbacks.onCursor(e.payload);
    });
    const u2 = await listen<WindowLedge[]>("trolly://ledges", (e) => {
      callbacks.onLedges(e.payload);
    });
    const u3 = await listen<{ intensity: number }>("trolly://keystroke-pulse", (e) => {
      callbacks.onKeystrokePulse(e.payload.intensity);
    });
    const u4 = await listen<RuntimeConfig>("trolly://config", (e) => {
      callbacks.onConfig(e.payload);
    });
    const u5 = await listen<{ kind: string }>("trolly://tray-command", (e) => {
      if (e.payload.kind === "center") callbacks.onCenterRequested();
    });
    const u6 = await listen<{ width: number; height: number }>("trolly://screen", (e) => {
      callbacks.onScreenResize(e.payload.width, e.payload.height);
    });
    const u7 = await listen<CoordinatorStatus>("trolly://coordinator", (e) => {
      callbacks.onCoordinatorStatus?.(e.payload);
    });

    this.unlisteners.push(u1, u2, u3, u4, u5, u6, u7);

    const [config, ledges, coord] = await Promise.all([
      invoke<RuntimeConfig>("get_runtime_config"),
      invoke<WindowLedge[]>("get_ledges"),
      invoke<CoordinatorStatus>("get_coordinator_status").catch(() => null),
    ]);

    callbacks.onConfig(config);
    callbacks.onLedges(ledges);
    if (coord) callbacks.onCoordinatorStatus?.(coord);
    return config;
  }

  public openAskTrollie(): void {
    if (!this.invokeFn) return;
    void this.invokeFn("open_ask_trollie").catch(() => {});
  }

  public triggerCoordinatorStop(): void {
    if (!this.invokeFn) return;
    void this.invokeFn("trigger_coordinator_stop").catch(() => {});
  }

  public setClickThrough(ignore: boolean): void {
    if (!this.invokeFn || this.ignoringCursor === ignore) return;
    this.ignoringCursor = ignore;
    void this.invokeFn("set_click_through", { ignore }).catch(() => {
      this.ignoringCursor = null;
    });
  }

  public nudgeCursor(dx: number, dy: number): void {
    if (!this.invokeFn) return;
    void this.invokeFn("nudge_cursor", { dx, dy }).catch(() => {});
  }

  public dispose(): void {
    for (const unlisten of this.unlisteners) {
      unlisten();
    }
    this.unlisteners = [];
  }
}
