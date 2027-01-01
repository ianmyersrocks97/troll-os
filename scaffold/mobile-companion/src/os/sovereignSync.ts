import { validatePrivateCoordinatorUrl } from '../bridge/crypto';
import { validateCartridgeManifest, type CartridgeManifest } from './cartridge';

export const TROLL_OS_MDNS_SERVICE_TYPE = '_trollos._tcp.local.';

export interface SyncEndpointCandidate {
  kind: 'mdns_lan' | 'tailscale' | 'manual';
  baseUrl: string;
  hostName?: string;
  port?: number;
}

export interface DownstreamCatalogResponse {
  ok: boolean;
  pc_node_id: string;
  mdns_service: string;
  tailscale_ip?: string | null;
  cartridges: CartridgeManifest[];
  fast_gate_rules_version: string;
  ui_skins: string[];
}

export interface UpstreamSyncPayload {
  device_id: string;
  conversation_logs: Array<{ ts: number; role: 'user' | 'trollie'; text: string }>;
  local_memories: Array<{ id: string; key: string; value: string; updated_at: number }>;
  offload_queue: Array<{
    idempotency_key: string;
    task_kind: 'heavy_reasoning' | 'video_gen' | 'research' | 'code_audit';
    prompt: string;
    preferred_cartridge_id?: string;
    created_at: number;
  }>;
}

export interface UpstreamSyncResult {
  ok: boolean;
  ingested_logs: number;
  ingested_memories: number;
  queued_offload_jobs: number;
}

/**
 * Sovereign PC-to-Phone Sync Client (Spec §6):
 * 1. Discovery: prefers LAN mDNS (`_trollos._tcp.local.`), automatically falls back to configured Tailscale IP.
 * 2. Downstream: pulls validated `cartridge.json` bundles, LoRA weights, fast-gate rules, and UI skins.
 * 3. Upstream: syncs conversation logs, local memories, and Offload Queue jobs to the user's Home PC.
 */
export class SovereignSyncClient {
  private bearerToken: string;
  private deviceId: string;
  private tailscaleFallbackUrl: string | null;
  private activeBaseUrl: string | null = null;
  private cachedCatalog = new Map<string, CartridgeManifest>();

  constructor(opts: { bearerToken: string; deviceId: string; tailscaleFallbackUrl?: string | null }) {
    this.bearerToken = opts.bearerToken;
    this.deviceId = opts.deviceId;
    this.tailscaleFallbackUrl = opts.tailscaleFallbackUrl
      ? validatePrivateCoordinatorUrl(opts.tailscaleFallbackUrl, true)
      : null;
  }

  public get resolvedBaseUrl(): string | null {
    return this.activeBaseUrl;
  }

  public get cachedCartridges(): CartridgeManifest[] {
    return [...this.cachedCatalog.values()];
  }

  /**
   * Resolves the best reachable Home PC endpoint:
   * tries discovered LAN mDNS peers first, then automatically falls back to the user's Tailscale IP.
   */
  public async discoverBestEndpoint(
    mdnsCandidates: SyncEndpointCandidate[],
    probeFn?: (url: string) => Promise<boolean>,
  ): Promise<SyncEndpointCandidate | null> {
    const ordered: SyncEndpointCandidate[] = [...mdnsCandidates];
    if (this.tailscaleFallbackUrl) {
      ordered.push({ kind: 'tailscale', baseUrl: this.tailscaleFallbackUrl });
    }

    const probe =
      probeFn ??
      (async (url: string) => {
        try {
          const res = await fetch(`${url}/api/v4/phone/health`, { method: 'GET', cache: 'no-store' });
          return res.ok;
        } catch {
          return false;
        }
      });

    for (const cand of ordered) {
      try {
        const cleanUrl = validatePrivateCoordinatorUrl(cand.baseUrl, true);
        if (await probe(cleanUrl)) {
          this.activeBaseUrl = cleanUrl;
          return { ...cand, baseUrl: cleanUrl };
        }
      } catch {
        continue;
      }
    }
    return null;
  }

  private headers(): Record<string, string> {
    return {
      Authorization: `Bearer ${this.bearerToken}`,
      'X-HG-Device-Id': this.deviceId,
      'Content-Type': 'application/json',
    };
  }

  public async pullDownstreamCatalog(baseUrl?: string): Promise<DownstreamCatalogResponse> {
    const target = validatePrivateCoordinatorUrl(baseUrl || this.activeBaseUrl || '', true);
    const res = await fetch(`${target}/api/v4/sync/catalog`, {
      method: 'GET',
      headers: this.headers(),
      cache: 'no-store',
    });
    if (!res.ok) throw new Error(`Sync catalog HTTP ${res.status}`);
    const raw = (await res.json()) as DownstreamCatalogResponse;

    const validated: CartridgeManifest[] = [];
    for (const entry of raw.cartridges ?? []) {
      const check = validateCartridgeManifest(entry);
      if (check.valid && check.manifest) {
        validated.push(check.manifest);
        this.cachedCatalog.set(check.manifest.id, check.manifest);
      }
    }
    return { ...raw, cartridges: validated };
  }

  public async pushUpstreamSync(payload: UpstreamSyncPayload, baseUrl?: string): Promise<UpstreamSyncResult> {
    const target = validatePrivateCoordinatorUrl(baseUrl || this.activeBaseUrl || '', true);
    const res = await fetch(`${target}/api/v4/sync/upstream`, {
      method: 'POST',
      headers: this.headers(),
      body: JSON.stringify(payload),
      cache: 'no-store',
    });
    if (!res.ok) throw new Error(`Upstream sync HTTP ${res.status}`);
    return (await res.json()) as UpstreamSyncResult;
  }
}
