/**
 * Endpoint validation & canonical Ed25519 request signing matching Troll OS
 * CoordinatorBridge.java and scaffold/v4_runtime/device_mesh.py.
 *
 * Security invariants:
 * - Only https:// private LAN (RFC1918), loopback, Tailscale CGNAT (100.64.0.0/10),
 *   Tailscale MagicDNS (*.ts.net), or IPv6 ULA (fc00::/7) endpoints allowed.
 * - Refuses http:// (except explicit localhost dev), wildcards, credentials in URL,
 *   and raw model ports (11434, 1234, 8080, 8081, 4000).
 */

const MODEL_PORTS = new Set([8080, 8081, 1234, 11434, 4000]);
export const DOMAIN_DEVICE_PAIR = 'hive.v4.device-pair\0';
export const DOMAIN_REMOTE_REQUEST = 'hive.v4.remote-request\0';

export function isAllowedPrivateHost(host: string): boolean {
  const h = host.toLowerCase().replace(/^\[|\]$/g, '');
  if (!h || h === '0.0.0.0' || h === '::') return false;
  if (h === 'localhost' || h === '127.0.0.1' || h === '::1') return true;
  if (h.endsWith('.ts.net') || h.endsWith('.local')) return true;
  if (h.includes(':')) {
    // IPv6 ULA fc00::/7
    const first = parseInt(h.split(':')[0] || '0', 16);
    return (first & 0xfe00) === 0xfc00;
  }
  const parts = h.split('.');
  if (parts.length !== 4 || parts.some((p) => !/^\d+$/.test(p))) return false;
  const nums = parts.map(Number);
  if (nums.some((n) => n < 0 || n > 255)) return false;
  const [a, b] = nums;
  return (
    a === 127 ||
    a === 10 ||
    (a === 172 && b >= 16 && b <= 31) ||
    (a === 192 && b === 168) ||
    (a === 100 && b >= 64 && b <= 127)
  );
}

export function validatePrivateCoordinatorUrl(rawUrl: string, allowLoopbackHttp = false): string {
  const trimmed = rawUrl.trim();
  if (!trimmed) throw new Error('Empty Home PC Bridge URL');
  const url = new URL(trimmed);
  const scheme = url.protocol.toLowerCase();
  const isLoopback = url.hostname === 'localhost' || url.hostname === '127.0.0.1' || url.hostname === '[::1]';
  if (scheme !== 'https:' && !(allowLoopbackHttp && scheme === 'http:' && isLoopback)) {
    throw new Error('Only https:// private LAN / Tailscale Home PC Bridge endpoints are allowed');
  }
  if (url.username || url.password) {
    throw new Error('Credentials in URL are refused');
  }
  if (url.search || url.hash) {
    throw new Error('Endpoint query/fragment refused');
  }
  const port = url.port ? Number(url.port) : scheme === 'https:' ? 443 : 80;
  if (!Number.isInteger(port) || port < 1 || port > 65535 || MODEL_PORTS.has(port)) {
    throw new Error(`Refused Coordinator port: ${port}`);
  }
  if (!isAllowedPrivateHost(url.hostname)) {
    throw new Error(`Non-private/public host refused: ${url.hostname}`);
  }
  return `${scheme}//${url.hostname}${url.port ? ':' + url.port : ''}`;
}

export function toHex(bytes: Uint8Array): string {
  return Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
}

export async function sha256Hex(data: string | Uint8Array): Promise<string> {
  const bytes = typeof data === 'string' ? new TextEncoder().encode(data) : data;
  const buf = await crypto.subtle.digest('SHA-256', bytes as BufferSource);
  return toHex(new Uint8Array(buf));
}

export function randomNonceHex(byteLen = 16): string {
  const b = new Uint8Array(byteLen);
  crypto.getRandomValues(b);
  return toHex(b);
}

export function canonicalRequestPayload(params: {
  deviceId: string;
  method: string;
  path: string;
  bodySha256: string;
  nonce: string;
  tsSec: number;
}): string {
  return JSON.stringify({
    body_sha256: params.bodySha256,
    device_id: params.deviceId,
    method: params.method.toUpperCase(),
    nonce: params.nonce,
    path: params.path,
    ts: params.tsSec,
  }).replace(/"ts":(\d+)/, '"ts":$1.0');
}
