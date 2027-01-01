/**
 * Native bridge adapter connecting the web layer to:
 * 1. Troll OS Android SingleGenieActivity (`window.GenieAndroid`) when embedded in Troll OS APK
 * 2. Capacitor native plugins (`TrollieAudio` for hardware AEC/NS + `TrollieTTS` for native Android TTS)
 */

export interface NativeGenieBridge {
  getConfig?: () => string;
  callAsync?: (reqId: string, op: string, payloadJson: string) => void;
}

export interface NativeAudioPlugin {
  enableVoiceCommunicationMode?: () => Promise<{ aecAvailable: boolean; nsAvailable: boolean; modeActive: boolean }>;
  disableVoiceCommunicationMode?: () => Promise<void>;
}

export interface NativeTTSPlugin {
  speak?: (opts: { text: string; rate?: number; pitch?: number }) => Promise<{ completed: boolean }>;
  stop?: () => Promise<void>;
}

export function getNativeGenieAndroid(): NativeGenieBridge | null {
  const b = (globalThis as Record<string, unknown>).GenieAndroid as NativeGenieBridge | undefined;
  if (b && typeof b.callAsync === 'function') return b;
  return null;
}

export function getCapacitorAudioPlugin(): NativeAudioPlugin | null {
  const cap = (globalThis as Record<string, any>).Capacitor;
  return (cap?.Plugins?.TrollieAudio as NativeAudioPlugin | undefined) ?? null;
}

export function getCapacitorTTSPlugin(): NativeTTSPlugin | null {
  const cap = (globalThis as Record<string, any>).Capacitor;
  return (cap?.Plugins?.TrollieTTS as NativeTTSPlugin | undefined) ?? null;
}

export async function configureMobileHardwareAEC(enable: boolean): Promise<boolean> {
  const plugin = getCapacitorAudioPlugin();
  if (!plugin) return false;
  try {
    if (enable && plugin.enableVoiceCommunicationMode) {
      const res = await plugin.enableVoiceCommunicationMode();
      return Boolean(res?.aecAvailable && res?.modeActive);
    }
    if (!enable && plugin.disableVoiceCommunicationMode) {
      await plugin.disableVoiceCommunicationMode();
    }
    return true;
  } catch {
    return false;
  }
}

export async function speakNativeTTS(text: string): Promise<boolean> {
  const plugin = getCapacitorTTSPlugin();
  if (!plugin?.speak) return false;
  try {
    const res = await plugin.speak({ text, rate: 1.02, pitch: 1.04 });
    return Boolean(res?.completed);
  } catch {
    return false;
  }
}

export async function stopNativeTTS(): Promise<void> {
  const plugin = getCapacitorTTSPlugin();
  if (!plugin?.stop) return;
  try {
    await plugin.stop();
  } catch {
    /* ignore */
  }
}
