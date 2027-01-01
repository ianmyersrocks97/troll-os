import {
  randomNonceHex,
  sha256Hex,
  validatePrivateCoordinatorUrl,
} from './crypto';
import { getNativeGenieAndroid } from './androidNativeBridge';

export type BridgeStatus =
  | 'unpaired'
  | 'connecting'
  | 'connected'
  | 'disconnected'
  | 'stopped'
  | 'stop_pending'
  | 'revoked';

export interface PCJobRecord {
  task_id: string;
  effect_id: string;
  revision: number;
  text: string;
  tool_form: string;
  active_form: string;
  state: 'active' | 'waiting_approval' | 'queued' | 'completed' | 'rejected' | 'stopped' | 'failed';
  progress?: number | null;
  result_summary?: string | null;
  result_digest?: string | null;
}

export interface BridgeStateSnapshot {
  ok: boolean;
  stop_latched: boolean;
  stop_incomplete?: boolean;
  queue_depth: number;
  active_task: PCJobRecord | null;
  active_form: string;
  recent_receipts?: PCJobRecord[];
  promoted_task?: PCJobRecord | null;
}

export interface PairingConfig {
  base_url: string;
  cert_sha256?: string;
  device_id?: string;
  bearer_token?: string;
  ntfy_topic?: string;
}

interface PairingInput extends PairingConfig {
  challenge_id?: string;
  nonce?: string;
  pairing_secret?: string;
}

export interface HermesBridgeCallbacks {
  onStatusChange: (status: BridgeStatus) => void;
  onJobUpdated: (job: PCJobRecord) => void;
  onJobCompleted: (job: PCJobRecord) => void;
  onJobFailed?: (job: PCJobRecord) => void;
  onJobRejected?: (text: string, reason: string) => void;
  onVisualEvent?: (payload: Record<string, unknown>) => void;
  onStopLatched: (latched: boolean, confirmedOnPc: boolean) => void;
}

export class HttpBridgeError extends Error {
  public readonly statusCode: number;
  public readonly errorCode: string;
  constructor(statusCode: number, message: string, errorCode = 'http_error') {
    super(message);
    this.statusCode = statusCode;
    this.errorCode = errorCode;
  }
}

interface OfflineDispatchItem {
  text: string;
  idempotencyKey: string;
  toolForm?: string;
  requiresApproval?: boolean;
}

const STORAGE_KEY = 'trollie-mobile-pc-bridge-v2';
const QUEUE_KEY = 'trollie-mobile-offline-queue-v1';
const PENDING_STOP_KEY = 'trollie-mobile-pending-stop-v1';
const SEEN_RECEIPTS_KEY = 'trollie-mobile-seen-receipts-v1';

/**
 * Hermes-Style Phone-to-Home-PC Dispatch & Persistence Bridge.
 * - Routes through Troll OS native `GenieAndroid.callAsync` when embedded in the Troll OS APK.
 * - Uses single-use 30s WebSocket tickets (no bearer tokens in URLs).
 * - Actively retries undelivered STOP every 2.5s even while the WebSocket stays open.
 * - Never persists a STOP bomb while unpaired.
 * - Clears stale waiting_approval/active jobs on STOP and surfaces promoted_task immediately.
 */
export class HermesPCBridge {
  private callbacks: HermesBridgeCallbacks;
  private config: PairingConfig | null = null;
  private status: BridgeStatus = 'unpaired';
  private ws: WebSocket | null = null;
  private reconnectTimer: number | null = null;
  private pendingStopTimer: number | null = null;
  private stopEpoch = 0;
  private pendingStop = false;
  private stopLatched = false;
  private offlineQueue: OfflineDispatchItem[] = [];
  private jobs = new Map<string, PCJobRecord>();
  private seenReceipts = new Set<string>();

  constructor(callbacks: HermesBridgeCallbacks) {
    this.callbacks = callbacks;
    this.loadPersistedState();
    if (this.pendingStop && this.config) {
      this.startPendingStopRetryLoop();
    }
  }

  public get connectionStatus(): BridgeStatus {
    return this.status;
  }

  public get isPaired(): boolean {
    return this.config !== null || getNativeGenieAndroid() !== null;
  }

  public get isStopLatched(): boolean {
    return this.stopLatched || this.pendingStop;
  }

  public get hasPendingStop(): boolean {
    return this.pendingStop;
  }

  public get pendingApprovalJob(): PCJobRecord | null {
    for (const j of this.jobs.values()) {
      if (j.state === 'waiting_approval') return j;
    }
    return null;
  }

  public get activeJobCount(): number {
    let n = 0;
    for (const j of this.jobs.values()) {
      if (j.state === 'active' || j.state === 'queued' || j.state === 'waiting_approval') n++;
    }
    return n + this.offlineQueue.length;
  }

  public getWebRTCOfferUrl(): string | null {
    if (!this.config) return null;
    return `${this.config.base_url}/api/v4/phone/webrtc/offer`;
  }

  public getAuthHeaders(): Record<string, string> {
    const headers: Record<string, string> = {};
    if (this.config?.device_id) headers['X-HG-Device-Id'] = this.config.device_id;
    if (this.config?.bearer_token) headers['Authorization'] = `Bearer ${this.config.bearer_token}`;
    return headers;
  }

  private setStatus(next: BridgeStatus): void {
    if (this.status === next) return;
    this.status = next;
    this.callbacks.onStatusChange(next);
  }

  private loadPersistedState(): void {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (raw) {
        const parsed = JSON.parse(raw) as PairingConfig;
        if (parsed?.base_url) {
          this.config = parsed;
          this.status = 'disconnected';
        }
      }
      const qRaw = localStorage.getItem(QUEUE_KEY);
      if (qRaw) {
        const q = JSON.parse(qRaw);
        if (Array.isArray(q)) this.offlineQueue = q;
      }
      // Only honor persisted pendingStop if actually paired with a PC
      this.pendingStop = Boolean(this.config && localStorage.getItem(PENDING_STOP_KEY) === '1');
      if (this.pendingStop) {
        this.status = 'stop_pending';
      } else {
        localStorage.removeItem(PENDING_STOP_KEY);
      }
      const seenRaw = localStorage.getItem(SEEN_RECEIPTS_KEY);
      if (seenRaw) {
        const arr = JSON.parse(seenRaw);
        if (Array.isArray(arr)) this.seenReceipts = new Set(arr.slice(-100));
      }
    } catch {
      /* ignore corrupted storage */
    }
  }

  private persistQueue(): void {
    try {
      localStorage.setItem(QUEUE_KEY, JSON.stringify(this.offlineQueue));
    } catch { /* ignore */ }
  }

  private persistPendingStop(pending: boolean): void {
    this.pendingStop = pending;
    try {
      if (pending && this.config) localStorage.setItem(PENDING_STOP_KEY, '1');
      else localStorage.removeItem(PENDING_STOP_KEY);
    } catch { /* ignore */ }
    if (pending && this.config) {
      this.startPendingStopRetryLoop();
    } else {
      this.stopPendingStopRetryLoop();
    }
  }

  private startPendingStopRetryLoop(): void {
    if (this.pendingStopTimer !== null || !this.config) return;
    this.pendingStopTimer = globalThis.setInterval(() => {
      if (!this.pendingStop || !this.config) {
        this.stopPendingStopRetryLoop();
        return;
      }
      void this.retryPendingStop().then((confirmed) => {
        if (confirmed) {
          this.callbacks.onStopLatched(true, true);
        }
      });
    }, 2500) as unknown as number;
  }

  private stopPendingStopRetryLoop(): void {
    if (this.pendingStopTimer !== null) {
      globalThis.clearInterval(this.pendingStopTimer);
      this.pendingStopTimer = null;
    }
  }

  private clearActiveAndWaitingJobsOnStop(): void {
    for (const [id, j] of this.jobs.entries()) {
      if (j.state === 'active' || j.state === 'waiting_approval') {
        this.jobs.set(id, { ...j, state: 'stopped', active_form: 'tool-shield' });
      }
    }
  }

  private markReceiptSeen(job: PCJobRecord): boolean {
    const key = `${job.task_id}:${job.revision}:${job.state}`;
    if (this.seenReceipts.has(key)) return false;
    this.seenReceipts.add(key);
    try {
      localStorage.setItem(SEEN_RECEIPTS_KEY, JSON.stringify([...this.seenReceipts].slice(-100)));
    } catch { /* ignore */ }
    return true;
  }

  private saveConfig(cfg: PairingConfig | null): void {
    this.config = cfg;
    try {
      if (cfg) {
        const sanitized: PairingConfig = {
          base_url: cfg.base_url,
          cert_sha256: cfg.cert_sha256,
          device_id: cfg.device_id,
          bearer_token: cfg.bearer_token,
          ntfy_topic: cfg.ntfy_topic,
        };
        localStorage.setItem(STORAGE_KEY, JSON.stringify(sanitized));
      } else {
        localStorage.removeItem(STORAGE_KEY);
      }
    } catch { /* ignore */ }
  }

  public async pair(rawInput: string): Promise<string> {
    let parsed: PairingInput;
    if (rawInput.startsWith('{')) {
      parsed = JSON.parse(rawInput) as PairingInput;
    } else {
      parsed = { base_url: rawInput };
    }
    const baseUrl = validatePrivateCoordinatorUrl(parsed.base_url, true);

    const native = getNativeGenieAndroid();
    if (native?.callAsync && parsed.cert_sha256 && parsed.challenge_id && parsed.nonce && parsed.pairing_secret) {
      // N7: Identify the PC by URL or pinned cert_sha256 ONLY (device_id identifies the phone, NOT the PC!)
      const sameNativePc = Boolean(
        this.config &&
          (this.config.base_url === baseUrl ||
            (this.config.cert_sha256 && this.config.cert_sha256 === parsed.cert_sha256)),
      );
      if (this.pendingStop && this.config && !sameNativePc) {
        throw new Error(
          'Cannot switch to a different PC while STOP is still undelivered to the previous PC; retry STOP or unpair first.',
        );
      }
      const prevNativeCfg = this.config;
      const keepPendingStopBefore = Boolean(this.pendingStop && sameNativePc);
      await this.invokeNative(native, 'pair', { ...parsed, base_url: baseUrl });
      const nextCfg: PairingConfig = {
        base_url: baseUrl,
        cert_sha256: parsed.cert_sha256,
        device_id: parsed.device_id || prevNativeCfg?.device_id || `trollie-phone-${randomNonceHex(4)}`,
      };
      // N7 native: Native CoordinatorBridge has ALREADY saved PC B's address & keys.
      // If STOP was triggered mid-pair for PC A, NEVER send PC A's STOP to PC B or let PC B's reply
      // clear PC A's STOP! Sync JS config to PC B, stop native STOP retries, and report honestly.
      if (this.pendingStop && prevNativeCfg && !sameNativePc) {
        this.disconnectStream();
        this.jobs.clear();
        this.persistPendingStop(false);
        this.stopLatched = false;
        this.saveConfig(nextCfg);
        this.setStatus('disconnected');
        this.callbacks.onJobRejected?.(
          'Emergency STOP',
          `STOP was not delivered to the previous PC (${prevNativeCfg.base_url}) because native pairing switched to ${baseUrl}.`,
        );
        throw new Error(
          `STOP was not delivered to the previous PC (${prevNativeCfg.base_url}): native pairing switched to ${baseUrl}.`,
        );
      }
      this.disconnectStream();
      this.jobs.clear();
      this.saveConfig(nextCfg);
      if (keepPendingStopBefore || (this.pendingStop && sameNativePc)) {
        this.persistPendingStop(true);
        await this.triggerGlobalStop();
      } else {
        this.persistPendingStop(false);
        await this.syncState();
      }
      return `Paired natively with ${baseUrl}`;
    }

    const candidate: PairingConfig = {
      base_url: baseUrl,
      cert_sha256: parsed.cert_sha256,
      device_id: parsed.device_id || `trollie-phone-${randomNonceHex(4)}`,
      bearer_token: parsed.bearer_token,
      ntfy_topic: parsed.ntfy_topic,
    };

    // N7: Check PC identity BEFORE probing (by base_url or cert_sha256 ONLY — NEVER phone device_id!)
    // and probe WITHOUT mutating this.config so a slow >2.5s probe can NEVER cause the retry timer
    // to send PC A's STOP to PC B!
    const prevCfg = this.config;
    const samePc = Boolean(
      prevCfg &&
        (prevCfg.base_url === candidate.base_url ||
          (prevCfg.cert_sha256 && candidate.cert_sha256 && prevCfg.cert_sha256 === candidate.cert_sha256)),
    );
    if (this.pendingStop && prevCfg && !samePc) {
      throw new Error(
        'Cannot switch to a different PC while STOP is still undelivered to the previous PC; retry STOP or unpair first.',
      );
    }

    let snap: BridgeStateSnapshot;
    try {
      snap = await this.requestJson<BridgeStateSnapshot>('GET', '/api/v4/phone/state', undefined, candidate);
    } catch (err) {
      if (!prevCfg) this.setStatus('unpaired');
      else if (!this.ws || this.ws.readyState !== WebSocket.OPEN) {
        this.setStatus(this.pendingStop ? 'stop_pending' : 'disconnected');
      }
      throw err;
    }

    // N7: Re-check pendingStop AFTER the probe await in case STOP was pressed while probing PC B!
    if (this.pendingStop && prevCfg && !samePc) {
      throw new Error(
        'Cannot switch to a different PC while STOP is still undelivered to the previous PC; retry STOP or unpair first.',
      );
    }

    if (this.pendingStop && prevCfg && samePc) {
      this.disconnectStream();
      this.jobs.clear();
      this.saveConfig(candidate);
      this.persistPendingStop(true);
      const confirmed = await this.retryPendingStop();
      this.callbacks.onStopLatched(true, confirmed);
      void this.connectStream();
      return confirmed
        ? `Re-paired with ${baseUrl} and delivered pending STOP.`
        : `Re-paired with ${baseUrl}; pending STOP still retrying.`;
    }
    this.disconnectStream();
    this.jobs.clear();
    this.saveConfig(candidate);
    this.persistPendingStop(false);
    this.applySnapshot(snap);
    this.setStatus(snap.stop_latched ? (snap.stop_incomplete ? 'stop_pending' : 'stopped') : 'connected');
    void this.connectStream();
    return `Verified & paired with ${baseUrl}`;
  }

  public async unpair(): Promise<void> {
    this.disconnectStream();
    this.stopPendingStopRetryLoop();
    const native = getNativeGenieAndroid();
    if (native?.callAsync) {
      try {
        await this.invokeNative(native, 'unpair', {});
      } catch { /* best effort */ }
    }
    this.offlineQueue = [];
    this.persistQueue();
    this.persistPendingStop(false);
    this.stopLatched = false;
    this.jobs.clear();
    this.saveConfig(null);
    this.setStatus('unpaired');
  }

  public async connectStream(): Promise<void> {
    if (!this.config) return;
    if (this.ws && (this.ws.readyState === WebSocket.OPEN || this.ws.readyState === WebSocket.CONNECTING)) {
      return;
    }
    if (typeof WebSocket === 'undefined') return;

    this.setStatus(this.pendingStop ? 'stop_pending' : 'connecting');

    let ticketParam = '';
    try {
      const t = await this.requestJson<{ ok: boolean; ticket: string }>('POST', '/api/v4/phone/stream-ticket', {});
      if (t?.ticket) ticketParam = `?ticket=${encodeURIComponent(t.ticket)}`;
    } catch {
      this.setStatus(this.pendingStop ? 'stop_pending' : 'disconnected');
      this.scheduleReconnect();
      return;
    }

    const wsUrl = this.config.base_url.replace(/^http/, 'ws') + '/api/v4/phone/stream' + ticketParam;
    try {
      const ws = new WebSocket(wsUrl);
      this.ws = ws;

      ws.onopen = async () => {
        if (this.ws !== ws) {
          ws.close();
          return;
        }
        if (this.pendingStop) {
          const confirmed = await this.retryPendingStop();
          if (!confirmed) return;
        }
        this.setStatus(this.stopLatched ? 'stopped' : 'connected');
        await this.syncState();
        if (!this.stopLatched && !this.pendingStop) {
          await this.flushOfflineQueue();
        }
      };

      ws.onmessage = (ev) => {
        if (this.ws !== ws) return;
        try {
          const msg = JSON.parse(String(ev.data)) as {
            type: string;
            job?: PCJobRecord;
            stop_latched?: boolean;
            stop_incomplete?: boolean;
            reject_incomplete?: boolean;
          };
          if (msg.type === 'job_updated' && msg.job) {
            this.jobs.set(msg.job.task_id, msg.job);
            if (msg.reject_incomplete) {
              this.callbacks.onJobRejected?.(
                msg.job.text,
                'Home PC coordinator has not confirmed rejection yet.',
              );
            }
            this.callbacks.onJobUpdated(msg.job);
          } else if (msg.type === 'job_completed' && msg.job) {
            this.jobs.set(msg.job.task_id, msg.job);
            if (this.markReceiptSeen(msg.job)) {
              this.callbacks.onJobCompleted(msg.job);
            }
          } else if (msg.type === 'job_failed' && msg.job) {
            this.jobs.set(msg.job.task_id, msg.job);
            if (this.markReceiptSeen(msg.job)) {
              this.callbacks.onJobFailed?.(msg.job);
            }
          } else if (msg.type === 'visual') {
            this.callbacks.onVisualEvent?.(msg as unknown as Record<string, unknown>);
          } else if (msg.type === 'stop_state') {
            const latched = Boolean(msg.stop_latched);
            const stopIncomplete = Boolean(msg.stop_incomplete);
            if (latched) {
              this.stopLatched = true;
              this.clearActiveAndWaitingJobsOnStop();
              if (stopIncomplete) {
                this.persistPendingStop(true);
                this.setStatus('stop_pending');
                this.callbacks.onStopLatched(true, false);
              } else {
                this.persistPendingStop(false);
                this.setStatus('stopped');
                this.callbacks.onStopLatched(true, true);
              }
            } else {
              // N2: NEVER let a stale/concurrent stop_state: false drop an undelivered pendingStop!
              if (this.pendingStop) {
                return;
              }
              this.stopLatched = false;
              this.setStatus('connected');
              this.callbacks.onStopLatched(false, true);
            }
          }
        } catch { /* ignore malformed frames */ }
      };

      ws.onclose = () => {
        if (this.ws !== ws) return;
        this.ws = null;
        if (this.config && this.status !== 'revoked') {
          this.setStatus(this.pendingStop ? 'stop_pending' : 'disconnected');
          this.scheduleReconnect();
        }
      };

      ws.onerror = () => {
        if (this.ws === ws) ws.close();
      };
    } catch {
      this.setStatus(this.pendingStop ? 'stop_pending' : 'disconnected');
      this.scheduleReconnect();
    }
  }

  public disconnectStream(): void {
    if (this.reconnectTimer !== null) {
      globalThis.clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
    if (this.ws) {
      const old = this.ws;
      this.ws = null;
      old.close();
    }
  }

  private scheduleReconnect(): void {
    if (this.reconnectTimer !== null || !this.config) return;
    this.reconnectTimer = globalThis.setTimeout(() => {
      this.reconnectTimer = null;
      void this.connectStream();
    }, 3500) as unknown as number;
  }

  public async dispatchJob(
    text: string,
    opts?: { toolForm?: string; requiresApproval?: boolean; idempotencyKey?: string },
  ): Promise<{ queuedOffline: boolean; rejected?: string; job?: PCJobRecord }> {
    if (this.isStopLatched) {
      return { queuedOffline: false, rejected: 'STOP is latched; clear STOP on your PC first.' };
    }

    const idempotencyKey = opts?.idempotencyKey || `tr-${Date.now().toString(36)}-${randomNonceHex(6)}`;
    const native = getNativeGenieAndroid();

    if (native?.callAsync) {
      const res = (await this.invokeNative(native, 'sendCommand', {
        text,
        idempotency_key: idempotencyKey,
      })) as { task?: PCJobRecord };
      if (res?.task) {
        this.jobs.set(res.task.task_id, res.task);
        this.callbacks.onJobUpdated(res.task);
        return { queuedOffline: false, job: res.task };
      }
      return { queuedOffline: false };
    }

    if (!this.config) {
      this.offlineQueue.push({
        text,
        idempotencyKey,
        toolForm: opts?.toolForm,
        requiresApproval: opts?.requiresApproval,
      });
      this.persistQueue();
      return { queuedOffline: true };
    }

    const myStopEpoch = this.stopEpoch;
    try {
      const data = await this.requestJson<{ ok: boolean; task?: PCJobRecord; stop_latched?: boolean }>(
        'POST',
        '/api/v4/phone/dispatch',
        {
          text,
          idempotency_key: idempotencyKey,
          tool_form: opts?.toolForm,
          requires_approval: Boolean(opts?.requiresApproval),
        },
      );
      if (myStopEpoch !== this.stopEpoch) {
        return { queuedOffline: false };
      }
      if (data.stop_latched) {
        this.stopLatched = true;
        this.clearActiveAndWaitingJobsOnStop();
        this.setStatus('stopped');
        this.callbacks.onStopLatched(true, true);
      }
      if (data.task) {
        this.jobs.set(data.task.task_id, data.task);
        this.callbacks.onJobUpdated(data.task);
        return { queuedOffline: false, job: data.task };
      }
      return { queuedOffline: false };
    } catch (err) {
      if (myStopEpoch !== this.stopEpoch || this.pendingStop || this.stopLatched) {
        return { queuedOffline: false, rejected: 'Superseded by STOP' };
      }
      if (err instanceof HttpBridgeError) {
        return { queuedOffline: false, rejected: err.message };
      }
      this.offlineQueue.push({
        text,
        idempotencyKey,
        toolForm: opts?.toolForm,
        requiresApproval: opts?.requiresApproval,
      });
      this.persistQueue();
      this.setStatus('disconnected');
      return { queuedOffline: true };
    }
  }

  public async approveJob(
    taskId: string,
    decision: 'approve' | 'reject' | 'complete',
    revision: number,
  ): Promise<PCJobRecord | null> {
    const existing = this.jobs.get(taskId);
    const native = getNativeGenieAndroid();
    let res: { task?: PCJobRecord; promoted_task?: PCJobRecord | null; reject_incomplete?: boolean } | null = null;

    if (native?.callAsync) {
      res = (await this.invokeNative(native, 'approve', {
        task_id: taskId,
        decision,
        revision,
        effect_id: existing?.effect_id || '',
      })) as { task?: PCJobRecord; promoted_task?: PCJobRecord | null; reject_incomplete?: boolean };
    } else {
      if (!this.config) return null;
      res = await this.requestJson<{
        ok: boolean;
        task?: PCJobRecord;
        promoted_task?: PCJobRecord | null;
        reject_incomplete?: boolean;
      }>('POST', '/api/v4/phone/approve', { task_id: taskId, decision, revision });
    }

    if (res?.task) {
      this.jobs.set(res.task.task_id, res.task);
      if (res.reject_incomplete) {
        this.callbacks.onJobRejected?.(
          res.task.text,
          'Home PC coordinator has not confirmed rejection yet.',
        );
      }
      if (res.task.state === 'completed' && this.markReceiptSeen(res.task)) {
        this.callbacks.onJobCompleted(res.task);
      } else {
        this.callbacks.onJobUpdated(res.task);
      }
    }
    if (res?.promoted_task) {
      this.jobs.set(res.promoted_task.task_id, res.promoted_task);
      this.callbacks.onJobUpdated(res.promoted_task);
    }
    return res?.task ?? null;
  }

  public async resumeQueue(): Promise<BridgeStateSnapshot> {
    if (this.pendingStop) {
      throw new Error('STOP is still pending delivery to your home PC; wait for confirmation first.');
    }
    const native = getNativeGenieAndroid();
    if (native?.callAsync) {
      const snap = (await this.invokeNative(native, 'resume', {})) as BridgeStateSnapshot;
      this.applySnapshot(snap);
      return snap;
    }
    if (!this.config) {
      throw new Error('Not paired with Home PC Bridge.');
    }
    const snap = await this.requestJson<BridgeStateSnapshot>('POST', '/api/v4/phone/resume', {});
    this.applySnapshot(snap);
    return snap;
  }

  public async triggerGlobalStop(): Promise<{ confirmedOnPc: boolean }> {
    this.stopEpoch++;
    this.offlineQueue = [];
    this.persistQueue();
    this.clearActiveAndWaitingJobsOnStop();

    const native = getNativeGenieAndroid();
    if (native?.callAsync) {
      // R10 Fix #1: Set pendingStop BEFORE awaiting native stop so pairing to a different PC cannot overlap an in-flight STOP!
      if (this.config) this.persistPendingStop(true);
      try {
        const res = (await this.invokeNative(native, 'stop', {})) as { stop_incomplete?: boolean } | null;
        if (res?.stop_incomplete) {
          this.stopLatched = true;
          this.persistPendingStop(true);
          this.setStatus('stop_pending');
          this.callbacks.onStopLatched(true, false);
          return { confirmedOnPc: false };
        }
        this.persistPendingStop(false);
        this.stopLatched = true;
        this.setStatus('stopped');
        this.callbacks.onStopLatched(true, true);
        return { confirmedOnPc: true };
      } catch {
        this.persistPendingStop(true);
        this.setStatus('stop_pending');
        this.callbacks.onStopLatched(true, false);
        return { confirmedOnPc: false };
      }
    }

    // If unpaired, halt local voice/visuals ONLY — never store a pendingStop bomb for a future PC!
    if (!this.config) {
      this.stopLatched = false;
      this.persistPendingStop(false);
      this.callbacks.onStopLatched(true, false);
      return { confirmedOnPc: false };
    }

    this.persistPendingStop(true);
    const confirmed = await this.retryPendingStop();
    this.callbacks.onStopLatched(true, confirmed);
    return { confirmedOnPc: confirmed };
  }

  public async retryPendingStop(): Promise<boolean> {
    // N7: Route native STOP retries through GenieAndroid.callAsync (signed/pinned), never unauthenticated HTTP!
    const native = getNativeGenieAndroid();
    if (native?.callAsync) {
      try {
        const res = (await this.invokeNative(native, 'stop', {})) as { stop_incomplete?: boolean } | null;
        if (res?.stop_incomplete) {
          this.stopLatched = true;
          this.setStatus('stop_pending');
          return false;
        }
        this.persistPendingStop(false);
        this.stopLatched = true;
        this.clearActiveAndWaitingJobsOnStop();
        this.setStatus('stopped');
        return true;
      } catch {
        this.setStatus('stop_pending');
        return false;
      }
    }

    if (!this.config) return false;
    try {
      const res = await this.requestJson<{ stop_incomplete?: boolean }>('POST', '/api/v4/phone/stop', {});
      if (res?.stop_incomplete) {
        this.stopLatched = true;
        this.setStatus('stop_pending');
        return false;
      }
      this.persistPendingStop(false);
      this.stopLatched = true;
      this.clearActiveAndWaitingJobsOnStop();
      this.setStatus('stopped');
      return true;
    } catch {
      this.setStatus('stop_pending');
      return false;
    }
  }

  public async syncState(): Promise<BridgeStateSnapshot | null> {
    const reqStopEpoch = this.stopEpoch;
    const native = getNativeGenieAndroid();
    if (native?.callAsync) {
      try {
        const snap = (await this.invokeNative(native, 'getState', {})) as BridgeStateSnapshot;
        this.applySnapshot(snap, reqStopEpoch);
        return snap;
      } catch {
        return null;
      }
    }
    if (!this.config) return null;
    try {
      if (this.pendingStop) {
        const ok = await this.retryPendingStop();
        if (!ok) return null;
      }
      const snapEpoch = this.stopEpoch;
      const snap = await this.requestJson<BridgeStateSnapshot>('GET', '/api/v4/phone/state');
      this.applySnapshot(snap, snapEpoch);
      return snap;
    } catch {
      return null;
    }
  }

  private applySnapshot(snap: BridgeStateSnapshot, requestStopEpoch?: number): void {
    // N2: NEVER let a stale /state reply (started before a newer STOP) cancel an undelivered pendingStop!
    if (requestStopEpoch !== undefined && requestStopEpoch !== this.stopEpoch) {
      return;
    }
    if (this.pendingStop && !snap.stop_latched) {
      return;
    }

    this.stopLatched = Boolean(snap.stop_latched);
    const stopIncomplete = Boolean(snap.stop_incomplete);
    if (this.stopLatched) {
      this.clearActiveAndWaitingJobsOnStop();
      if (stopIncomplete) {
        this.persistPendingStop(true);
        this.setStatus('stop_pending');
        this.callbacks.onStopLatched(true, false);
      } else {
        this.persistPendingStop(false);
        this.setStatus('stopped');
        this.callbacks.onStopLatched(true, true);
      }
    } else if (this.status === 'stopped') {
      this.setStatus('connected');
      this.callbacks.onStopLatched(false, true);
    }

    if (snap.active_task) {
      this.jobs.set(snap.active_task.task_id, snap.active_task);
      this.callbacks.onJobUpdated(snap.active_task);
    }
    if (snap.promoted_task) {
      this.jobs.set(snap.promoted_task.task_id, snap.promoted_task);
      this.callbacks.onJobUpdated(snap.promoted_task);
    }

    for (const r of snap.recent_receipts ?? []) {
      if (!r?.task_id) continue;
      this.jobs.set(r.task_id, r);
      if (r.state === 'completed' && this.markReceiptSeen(r)) {
        this.callbacks.onJobCompleted(r);
      } else if (r.state === 'failed' && this.markReceiptSeen(r)) {
        this.callbacks.onJobFailed?.(r);
      }
    }
  }

  private async flushOfflineQueue(): Promise<void> {
    if (!this.config || this.offlineQueue.length === 0 || this.isStopLatched) return;
    const pending = [...this.offlineQueue];
    this.offlineQueue = [];
    this.persistQueue();
    for (const item of pending) {
      if (this.isStopLatched) break;
      const res = await this.dispatchJob(item.text, {
        toolForm: item.toolForm,
        requiresApproval: item.requiresApproval,
        idempotencyKey: item.idempotencyKey,
      });
      if (res.rejected) {
        this.callbacks.onJobRejected?.(item.text, res.rejected);
      }
    }
  }

  private async requestJson<T>(
    method: 'GET' | 'POST',
    path: string,
    body?: Record<string, unknown>,
    overrideConfig?: PairingConfig,
  ): Promise<T> {
    const cfg = overrideConfig ?? this.config;
    if (!cfg) throw new Error('Not paired with Home PC Bridge');
    const rawBody = body !== undefined ? JSON.stringify(body) : '';
    const bodySha = await sha256Hex(rawBody);
    const nonce = randomNonceHex(16);
    const tsSec = Math.floor(Date.now() / 1000);

    const headers: Record<string, string> = {
      'X-HG-Device-Id': cfg.device_id || 'trollie-mobile',
      'X-HG-Device-Nonce': nonce,
      'X-HG-Device-Ts': String(tsSec),
      'X-HG-Body-Sha256': bodySha,
    };
    if (cfg.bearer_token) {
      headers['Authorization'] = `Bearer ${cfg.bearer_token}`;
    }
    if (method !== 'GET') {
      headers['Content-Type'] = 'application/json';
    }

    const res = await fetch(cfg.base_url + path, {
      method,
      headers,
      body: method === 'GET' ? undefined : rawBody,
      cache: 'no-store',
    });

    if (!res.ok) {
      const errData = await res.json().catch(() => ({}));
      const errCode = String(errData?.error_code || 'http_error');
      if (res.status === 401 || res.status === 403) {
        if (errCode === 'device_revoked') {
          this.setStatus('revoked');
        }
      }
      throw new HttpBridgeError(res.status, String(errData?.detail || `Bridge HTTP ${res.status}`), errCode);
    }
    return (await res.json()) as T;
  }

  private invokeNative(
    native: NonNullable<ReturnType<typeof getNativeGenieAndroid>>,
    op: string,
    payload: Record<string, unknown>,
  ): Promise<unknown> {
    return new Promise((resolve, reject) => {
      const reqId = `nat-${randomNonceHex(6)}`;
      const prev = (globalThis as Record<string, any>).__genieBridgeResolve;
      (globalThis as Record<string, any>).__genieBridgeResolve = (id: string, raw: string) => {
        if (id !== reqId) {
          if (typeof prev === 'function') prev(id, raw);
          return;
        }
        try {
          const obj = JSON.parse(raw);
          if (obj?.ok === false) reject(new Error(obj.error || 'Native bridge error'));
          else resolve(obj);
        } catch (e) {
          reject(e);
        }
      };
      native.callAsync?.(reqId, op, JSON.stringify(payload));
    });
  }
}
