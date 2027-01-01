import { describe, expect, it, vi } from 'vitest';
import {
  canonicalRequestPayload,
  isAllowedPrivateHost,
  validatePrivateCoordinatorUrl,
} from '../src/bridge/crypto';
import { HermesPCBridge } from '../src/bridge/hermesBridge';

function mockStorage(): Storage {
  const map = new Map<string, string>();
  return {
    get length() { return map.size; },
    clear() { map.clear(); },
    getItem(k: string) { return map.get(k) ?? null; },
    key(i: number) { return [...map.keys()][i] ?? null; },
    removeItem(k: string) { map.delete(k); },
    setItem(k: string, v: string) { map.set(k, v); },
  };
}

describe('Hermes PC Bridge crypto & private-network invariants', () => {
  it('accepts LAN RFC1918, Tailscale CGNAT/MagicDNS, IPv6 ULA, and loopback only', () => {
    expect(isAllowedPrivateHost('192.168.1.42')).toBe(true);
    expect(isAllowedPrivateHost('10.0.0.8')).toBe(true);
    expect(isAllowedPrivateHost('100.88.12.5')).toBe(true);
    expect(isAllowedPrivateHost('home-pc.tail9a21.ts.net')).toBe(true);
    expect(isAllowedPrivateHost('fd12::1')).toBe(true);
    expect(isAllowedPrivateHost('8.8.8.8')).toBe(false);
    expect(isAllowedPrivateHost('evil.example.com')).toBe(false);
    expect(isAllowedPrivateHost('0.0.0.0')).toBe(false);
  });

  it('refuses cleartext remote HTTP, public IPs, credentials, and raw LLM model ports', () => {
    expect(validatePrivateCoordinatorUrl('https://100.88.12.5:8843')).toBe('https://100.88.12.5:8843');
    expect(() => validatePrivateCoordinatorUrl('http://192.168.1.42:8843')).toThrow();
    expect(() => validatePrivateCoordinatorUrl('https://8.8.8.8:8843')).toThrow();
    expect(() => validatePrivateCoordinatorUrl('https://192.168.1.42:11434')).toThrow();
    expect(() => validatePrivateCoordinatorUrl('https://user:pass@192.168.1.42:8843')).toThrow();
  });

  it('formats canonical request JSON matching CoordinatorBridge.java & device_mesh.py', () => {
    const out = canonicalRequestPayload({
      deviceId: 'phone-abc',
      method: 'post',
      path: '/api/v4/phone/dispatch',
      bodySha256: 'deadbeef',
      nonce: '1234',
      tsSec: 1767200000,
    });
    expect(out).toBe(
      '{"body_sha256":"deadbeef","device_id":"phone-abc","method":"POST","nonce":"1234","path":"/api/v4/phone/dispatch","ts":1767200000.0}',
    );
  });

  it('persists unconfirmed STOP across restarts and never re-queues HTTP 4xx errors', async () => {
    const ls = mockStorage();
    vi.stubGlobal('localStorage', ls);
    vi.stubGlobal('WebSocket', undefined);

    // Pair against a mocked healthy PC bridge
    const fetchMock = vi.fn();
    vi.stubGlobal('fetch', fetchMock);
    fetchMock.mockResolvedValueOnce({
      ok: true,
      status: 200,
      json: async () => ({ ok: true, stop_latched: false, queue_depth: 0, active_task: null, active_form: 'breathe' }),
    });

    const completed: string[] = [];
    const bridge = new HermesPCBridge({
      onStatusChange: () => {},
      onJobUpdated: () => {},
      onJobCompleted: (j) => completed.push(j.task_id),
      onStopLatched: () => {},
    });

    await bridge.pair(JSON.stringify({ base_url: 'https://192.168.1.42:8843', bearer_token: 'tok-1', pairing_secret: 'should-not-persist' }));
    // pairing_secret must NEVER be persisted in localStorage
    expect(ls.getItem('trollie-mobile-pc-bridge-v2')).not.toContain('should-not-persist');

    // HTTP 422 / 409 must return rejected without going offline or re-queuing
    fetchMock.mockResolvedValueOnce({
      ok: false,
      status: 422,
      json: async () => ({ detail: 'Invalid job text', error_code: 'invalid_request' }),
    });
    const rej = await bridge.dispatchJob('bad');
    expect(rej.queuedOffline).toBe(false);
    expect(rej.rejected).toContain('Invalid job text');
    expect(bridge.activeJobCount).toBe(0);

    // Failed STOP marks confirmedOnPc=false and persists across restart
    fetchMock.mockRejectedValueOnce(new Error('network down'));
    const stopRes = await bridge.triggerGlobalStop();
    expect(stopRes.confirmedOnPc).toBe(false);
    expect(bridge.connectionStatus).toBe('stop_pending');
    expect(ls.getItem('trollie-mobile-pending-stop-v1')).toBe('1');

    // Re-instantiating after restart still sees pendingStop and delivers STOP first on syncState
    const bridge2 = new HermesPCBridge({
      onStatusChange: () => {},
      onJobUpdated: () => {},
      onJobCompleted: (j) => completed.push(j.task_id),
      onStopLatched: () => {},
    });
    expect(bridge2.connectionStatus).toBe('stop_pending');

    fetchMock
      .mockResolvedValueOnce({ ok: true, status: 200, json: async () => ({ ok: true, stop_latched: true }) })
      .mockResolvedValueOnce({
        ok: true,
        status: 200,
        json: async () => ({
          ok: true,
          stop_latched: true,
          queue_depth: 0,
          active_task: null,
          active_form: 'tool-shield',
          recent_receipts: [
            {
              task_id: 'job-slept-1',
              effect_id: 'eff-1',
              revision: 2,
              text: 'Research benchmarks',
              tool_form: 'lens',
              active_form: 'joy',
              state: 'completed',
              result_summary: 'Done while asleep',
            },
          ],
        }),
      });
    await bridge2.syncState();
    expect(ls.getItem('trollie-mobile-pending-stop-v1')).toBeNull();
    expect(completed).toEqual(['job-slept-1']);

    vi.unstubAllGlobals();
  });

  it('never persists STOP while unpaired, retries pending STOP on timer, and surfaces promoted approvals', async () => {
    const realSetTimeout = globalThis.setTimeout;
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout', 'setInterval', 'clearInterval', 'Date'] });
    const ls = mockStorage();
    vi.stubGlobal('localStorage', ls);
    vi.stubGlobal('WebSocket', undefined);
    const fetchMock = vi.fn();
    vi.stubGlobal('fetch', fetchMock);

    const updated: string[] = [];
    const bridge = new HermesPCBridge({
      onStatusChange: () => {},
      onJobUpdated: (j) => updated.push(`${j.task_id}:${j.state}`),
      onJobCompleted: () => {},
      onStopLatched: () => {},
    });

    // Blocker #10: STOP while unpaired must NOT store a pendingStop bomb for the next PC
    const unpairedStop = await bridge.triggerGlobalStop();
    expect(unpairedStop.confirmedOnPc).toBe(false);
    expect(ls.getItem('trollie-mobile-pending-stop-v1')).toBeNull();
    await expect(bridge.resumeQueue()).rejects.toThrow(/Not paired/);

    // Pair cleanly
    fetchMock.mockResolvedValueOnce({
      ok: true,
      status: 200,
      json: async () => ({ ok: true, stop_latched: false, queue_depth: 0, active_task: null, active_form: 'breathe' }),
    });
    await bridge.pair(JSON.stringify({ base_url: 'https://192.168.1.42:8843', bearer_token: 'tok-2' }));
    expect(bridge.isStopLatched).toBe(false);

    // Blocker #11: Rejecting job A with promoted_task B (waiting_approval) surfaces B immediately
    fetchMock.mockResolvedValueOnce({
      ok: true,
      status: 200,
      json: async () => ({
        ok: true,
        task: { task_id: 'job-A', effect_id: 'eA', revision: 2, text: 'A', tool_form: 'desk', active_form: 'broken', state: 'rejected' },
        promoted_task: { task_id: 'job-B', effect_id: 'eB', revision: 2, text: 'Delete B', tool_form: 'desk', active_form: 'tool-orb', state: 'waiting_approval' },
      }),
    });
    await bridge.approveJob('job-A', 'reject', 1);
    expect(bridge.pendingApprovalJob?.task_id).toBe('job-B');
    expect(updated).toContain('job-B:waiting_approval');

    // Blocker #9 & R4-4: Failed STOP / stop_incomplete actively retries on its timer even without WS reconnect
    let stopAttempt = 0;
    fetchMock.mockImplementation(async (url: string) => {
      if (String(url).endsWith('/api/v4/phone/stop')) {
        stopAttempt++;
        if (stopAttempt === 1) throw new Error('transient');
        if (stopAttempt === 2) {
          return { ok: true, status: 200, json: async () => ({ ok: true, stop_latched: true, stop_incomplete: true }) };
        }
        return { ok: true, status: 200, json: async () => ({ ok: true, stop_latched: true, stop_incomplete: false }) };
      }
      throw new Error('offline stream-ticket');
    });

    const s1 = await bridge.triggerGlobalStop();
    expect(s1.confirmedOnPc).toBe(false);
    expect(bridge.pendingApprovalJob).toBeNull(); // Stale approval cleared on STOP!
    await expect(bridge.resumeQueue()).rejects.toThrow(/pending/i);

    const flushAsync = async () => {
      await new Promise<void>((r) => realSetTimeout(r, 15));
    };

    // Attempt 2 returns stop_incomplete: true -> keeps pendingStop retrying instead of falsely reporting halted
    await vi.advanceTimersByTimeAsync(2600);
    await flushAsync();
    expect(bridge.hasPendingStop).toBe(true);
    expect(bridge.connectionStatus).toBe('stop_pending');

    // Attempt 3 confirms downstream STOP -> clears pendingStop and settles in stopped
    await vi.advanceTimersByTimeAsync(2600);
    await flushAsync();
    expect(bridge.hasPendingStop).toBe(false);
    expect(bridge.connectionStatus).toBe('stopped');

    // R5 Blocker 1 (R4-4): WebSocket-connected stop_state with stop_incomplete: true MUST NOT cancel pendingStop!
    let wsInstance: { onopen?: () => void; onmessage?: (ev: { data: string }) => void; readyState: number; close: () => void } | null = null;
    class FakeWebSocket {
      public static OPEN = 1;
      public static CONNECTING = 0;
      public readyState = 1;
      public onopen: (() => void) | null = null;
      public onmessage: ((ev: { data: string }) => void) | null = null;
      public onclose: (() => void) | null = null;
      public onerror: (() => void) | null = null;
      constructor() {
        wsInstance = this as any;
      }
      close() {
        this.readyState = 3;
      }
    }
    vi.stubGlobal('WebSocket', FakeWebSocket as unknown as typeof WebSocket);
    let wsStopRetries = 0;
    fetchMock.mockImplementation(async (url: string) => {
      if (String(url).endsWith('/api/v4/phone/stream-ticket')) {
        return { ok: true, status: 200, json: async () => ({ ok: true, ticket: 't-ws-1' }) };
      }
      if (String(url).endsWith('/api/v4/phone/stop')) {
        wsStopRetries++;
        return { ok: true, status: 200, json: async () => ({ ok: true, stop_latched: true, stop_incomplete: true }) };
      }
      return { ok: true, status: 200, json: async () => ({ ok: true, stop_latched: true, stop_incomplete: true, queue_depth: 0, active_task: null, active_form: 'tool-shield' }) };
    });
    await bridge.connectStream();
    expect(wsInstance).not.toBeNull();
    wsInstance!.onmessage?.({ data: JSON.stringify({ type: 'stop_state', stop_latched: true, stop_incomplete: true }) });
    expect(bridge.hasPendingStop).toBe(true);
    expect(bridge.connectionStatus).toBe('stop_pending');
    await vi.advanceTimersByTimeAsync(2600);
    await flushAsync();
    expect(wsStopRetries).toBeGreaterThanOrEqual(1);
    expect(bridge.hasPendingStop).toBe(true);

    // N2: A stale /state reply (requested BEFORE a newer STOP) must NEVER cancel an undelivered pendingStop!
    let resolveStaleState!: (v: unknown) => void;
    fetchMock.mockImplementation(async (url: string) => {
      if (String(url).endsWith('/api/v4/phone/state')) {
        return new Promise((r) => { resolveStaleState = r; });
      }
      throw new Error('stop offline');
    });
    // Temporarily clear pendingStop to issue /state, then trigger STOP while /state is in flight
    (bridge as any).persistPendingStop(false);
    const staleSync = bridge.syncState();
    await flushAsync();
    const stopRes = await bridge.triggerGlobalStop();
    expect(stopRes.confirmedOnPc).toBe(false);
    expect(bridge.hasPendingStop).toBe(true);
    // Now the stale /state reply arrives with stop_latched: false!
    resolveStaleState({
      ok: true,
      status: 200,
      json: async () => ({ ok: true, stop_latched: false, queue_depth: 0, active_task: null, active_form: 'breathe' }),
    });
    await staleSync;
    expect(bridge.hasPendingStop).toBe(true);
    expect(bridge.connectionStatus).toBe('stop_pending');

    // N2: WebSocket stop_state: false while pendingStop is STILL undelivered must NOT clear pendingStop!
    wsInstance!.onmessage?.({ data: JSON.stringify({ type: 'stop_state', stop_latched: false }) });
    expect(bridge.hasPendingStop).toBe(true);
    expect(bridge.connectionStatus).toBe('stop_pending');

    // N7: Switching to a DIFFERENT PC (even with the SAME phone device_id!) while pendingStop is undelivered
    // MUST be refused immediately (never probes or sends PC A's STOP to PC B!)
    await expect(
      bridge.pair(
        JSON.stringify({
          base_url: 'https://192.168.1.99:8843',
          bearer_token: 'other-pc',
          device_id: 'same-phone-id',
        }),
      ),
    ).rejects.toThrow(/different PC/i);
    expect(bridge.hasPendingStop).toBe(true);

    // N7 mid-probe race: STOP pressed while probing a DIFFERENT PC must abort the switch and keep pendingStop for PC A!
    (bridge as any).persistPendingStop(false);
    let resolveProbe!: (v: unknown) => void;
    fetchMock.mockImplementation(async (url: string) => {
      if (String(url).includes('192.168.1.99')) {
        return new Promise((r) => { resolveProbe = r; });
      }
      throw new Error('PC A offline');
    });
    const pairPromise = bridge.pair(
      JSON.stringify({ base_url: 'https://192.168.1.99:8843', bearer_token: 'other-pc' }),
    );
    await flushAsync();
    // User hits STOP while PC B probe is in flight (PC A is offline)
    await bridge.triggerGlobalStop();
    expect(bridge.hasPendingStop).toBe(true);
    // Now PC B's probe finishes
    resolveProbe({
      ok: true,
      status: 200,
      json: async () => ({ ok: true, stop_latched: false, queue_depth: 0, active_task: null, active_form: 'breathe' }),
    });
    await expect(pairPromise).rejects.toThrow(/different PC/i);
    expect(bridge.hasPendingStop).toBe(true);

    // N7 native mid-pair conflict: if native pair() already switched keys to PC B while STOP was pressed for PC A,
    // JS MUST NOT send PC A's STOP to PC B or falsely report STOP confirmed — it syncs config to PC B and alerts user!
    const rejectedAlerts: string[] = [];
    const nativeCalls: Array<{ op: string; payload: any }> = [];
    let resolveNativePair!: () => void;
    const mockNative = {
      callAsync: (reqId: string, op: string, payloadJson: string) => {
        const payload = JSON.parse(payloadJson);
        nativeCalls.push({ op, payload });
        const resolve = (globalThis as any).__genieBridgeResolve;
        if (op === 'pair') {
          resolveNativePair = () => resolve(reqId, JSON.stringify({ ok: true }));
        } else if (op === 'stop') {
          // Simulate Troll OS BridgeSessionGate rejecting STOP while pair is in flight
          resolve(reqId, JSON.stringify({ ok: false, error: 'pair_in_flight' }));
        } else {
          resolve(reqId, JSON.stringify({ ok: true, stop_latched: false, queue_depth: 0, active_task: null, active_form: 'breathe' }));
        }
      },
    };
    await bridge.unpair();
    ls.removeItem('trollie-mobile-pending-stop-v1');
    vi.stubGlobal('GenieAndroid', mockNative);
    const nativeBridge = new HermesPCBridge({
      onStatusChange: () => {},
      onJobUpdated: () => {},
      onJobCompleted: () => {},
      onJobRejected: (_t, reason) => rejectedAlerts.push(reason),
      onStopLatched: () => {},
    });
    (nativeBridge as any).saveConfig({ base_url: 'https://192.168.1.10:8843', cert_sha256: 'cert-A', device_id: 'dev-1' });
    const nativePairPromise = nativeBridge.pair(
      JSON.stringify({
        base_url: 'https://192.168.1.20:8843',
        cert_sha256: 'cert-B',
        challenge_id: 'ch-1',
        nonce: 'n-1',
        pairing_secret: 'sec-1',
      }),
    );
    await flushAsync();
    await nativeBridge.triggerGlobalStop();
    resolveNativePair();
    await expect(nativePairPromise).rejects.toThrow(/STOP was not delivered to the previous PC/i);
    expect(nativeBridge.hasPendingStop).toBe(false);
    expect(rejectedAlerts.some((m) => m.includes('STOP was not delivered to the previous PC'))).toBe(true);
    // Advance timers: ZERO further native STOP retries sent to PC B!
    const stopsBefore = nativeCalls.filter((c) => c.op === 'stop').length;
    await vi.advanceTimersByTimeAsync(6000);
    await flushAsync();
    expect(nativeCalls.filter((c) => c.op === 'stop').length).toBe(stopsBefore);

    // R10 Fix #1: Native triggerGlobalStop sets pendingStop BEFORE awaiting native stop,
    // so pairing to PC C while STOP to PC B is still in flight is blocked immediately!
    let resolveInFlightStop!: () => void;
    const mockNativeSlowStop = {
      callAsync: (reqId: string, op: string) => {
        const resolve = (globalThis as any).__genieBridgeResolve;
        if (op === 'stop') {
          resolveInFlightStop = () => resolve(reqId, JSON.stringify({ ok: true }));
        } else {
          resolve(reqId, JSON.stringify({ ok: true }));
        }
      },
    };
    vi.stubGlobal('GenieAndroid', mockNativeSlowStop);
    const stopFlightPromise = nativeBridge.triggerGlobalStop();
    expect(nativeBridge.hasPendingStop).toBe(true);
    await expect(
      nativeBridge.pair(
        JSON.stringify({
          base_url: 'https://192.168.1.30:8843',
          cert_sha256: 'cert-C',
          challenge_id: 'ch-2',
          nonce: 'n-2',
          pairing_secret: 'sec-2',
        }),
      ),
    ).rejects.toThrow(/different PC/i);
    resolveInFlightStop();
    await stopFlightPromise;

    vi.useRealTimers();
    vi.unstubAllGlobals();
  });
});
