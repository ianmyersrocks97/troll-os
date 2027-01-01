import { validatePrivateCoordinatorUrl } from '../bridge/crypto';

export type CartridgeSlotType =
  | 'orchestrator'
  | 'heavy_worker'
  | 'lora_persona'
  | 'micro_verifier'
  | 'media_worker';

export type CartridgeEngine = 'llama_cpp' | 'litert' | 'mlx' | 'onnx' | 'webgpu';

export type ThermalFallbackMode = 'drop_3d' | 'queue_to_pc' | 'throttle_batch';

export type LicenseIsolation = 'in_process' | 'cli' | 'local_port';

export interface CartridgeToolDefinition {
  name: string;
  description: string;
  parameters?: Record<string, unknown>;
  requires_approval?: boolean;
}

export interface CartridgeManifest {
  schema_version: '1.0';
  id: string;
  name: string;
  version: string;
  slot_type: CartridgeSlotType;
  min_ram_gb: number;
  estimated_vram_mb: number;
  recommended_ctx: number;
  engine: CartridgeEngine;
  params_billions?: number;
  quantization?: string;
  base_model_sha256?: string;
  weights_sha256?: string;
  weights_url: string;
  system_prompt: string;
  tool_definitions: CartridgeToolDefinition[];
  ui_skin_ref: string;
  thermal_fallback_mode: ThermalFallbackMode;
  license: string;
  license_isolation?: LicenseIsolation;
}

const ALLOWED_KEYS = new Set([
  'schema_version',
  'id',
  'name',
  'version',
  'slot_type',
  'min_ram_gb',
  'estimated_vram_mb',
  'recommended_ctx',
  'engine',
  'params_billions',
  'quantization',
  'base_model_sha256',
  'weights_sha256',
  'weights_url',
  'system_prompt',
  'tool_definitions',
  'ui_skin_ref',
  'thermal_fallback_mode',
  'license',
  'license_isolation',
]);

const SLOT_TYPES = new Set<CartridgeSlotType>([
  'orchestrator',
  'heavy_worker',
  'lora_persona',
  'micro_verifier',
  'media_worker',
]);

const ENGINES = new Set<CartridgeEngine>(['llama_cpp', 'litert', 'mlx', 'onnx', 'webgpu']);
const THERMAL_MODES = new Set<ThermalFallbackMode>(['drop_3d', 'queue_to_pc', 'throttle_batch']);
const ISOLATIONS = new Set<LicenseIsolation>(['in_process', 'cli', 'local_port']);

const ID_RE = /^[a-z0-9][a-z0-9._-]{1,63}$/;
const SEMVER_RE = /^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?$/;
const SHA256_RE = /^[a-f0-9]{64}$/;
const QUANT_RE = /^[A-Za-z0-9_.-]{2,24}$/;
// R4-6: Catch all GPL/AGPL variants ("GPLv3", "AGPLv3", "GPL3", "GNU GPL, version 2", "GPL/MIT", "(GPL)", "GPL+", "General Public License v3")
const COPYLEFT_RE = /(?:(?:^|[^a-z])a?gpl(?:$|[^a-z]|v?\d)|(?:gnu\s+)?(?:affero\s+)?general\s+public\s+licen[cs]e)/i;

export interface CartridgeValidationResult {
  valid: boolean;
  errors: string[];
  manifest?: CartridgeManifest;
}

export function isAllowedWeightsUrl(rawUrl: string): boolean {
  let u: URL;
  try {
    u = new URL(rawUrl);
  } catch {
    return false;
  }
  if (u.username || u.password) return false;
  const host = u.hostname.toLowerCase();
  if (host === '0.0.0.0' || host === '::' || host === '[::]') return false;
  if (u.protocol === 'https:' && (host === 'huggingface.co' || host.endsWith('.huggingface.co') || host === 'hf.co')) {
    return true;
  }
  try {
    validatePrivateCoordinatorUrl(rawUrl, true);
    return true;
  } catch {
    return false;
  }
}

export function validateCartridgeManifest(input: unknown): CartridgeValidationResult {
  const errors: string[] = [];
  if (!input || typeof input !== 'object' || Array.isArray(input)) {
    return { valid: false, errors: ['Manifest must be a JSON object'] };
  }
  const m = input as Record<string, unknown>;

  for (const key of Object.keys(m)) {
    if (!ALLOWED_KEYS.has(key)) {
      errors.push(`Unknown property not allowed by schema: ${key}`);
    }
  }

  if (m.schema_version !== '1.0') errors.push('schema_version must be "1.0"');
  if (typeof m.id !== 'string' || !ID_RE.test(m.id)) errors.push('id must match ^[a-z0-9][a-z0-9._-]{1,63}$');
  if (typeof m.name !== 'string' || m.name.trim().length === 0 || m.name.length > 120) {
    errors.push('name must be a non-empty string (<=120 chars)');
  }
  if (typeof m.version !== 'string' || !SEMVER_RE.test(m.version)) errors.push('version must be valid SemVer');
  if (typeof m.slot_type !== 'string' || !SLOT_TYPES.has(m.slot_type as CartridgeSlotType)) {
    errors.push('slot_type must be orchestrator|heavy_worker|lora_persona|micro_verifier|media_worker');
  }
  if (typeof m.min_ram_gb !== 'number' || !Number.isFinite(m.min_ram_gb) || m.min_ram_gb < 1 || m.min_ram_gb > 128) {
    errors.push('min_ram_gb must be a number between 1 and 128');
  }
  if (
    typeof m.estimated_vram_mb !== 'number' ||
    !Number.isInteger(m.estimated_vram_mb) ||
    m.estimated_vram_mb < 16 ||
    m.estimated_vram_mb > 65536
  ) {
    errors.push('estimated_vram_mb must be an integer between 16 and 65536');
  }
  if (
    typeof m.recommended_ctx !== 'number' ||
    !Number.isInteger(m.recommended_ctx) ||
    m.recommended_ctx < 256 ||
    m.recommended_ctx > 131072
  ) {
    errors.push('recommended_ctx must be an integer between 256 and 131072');
  }
  if (typeof m.engine !== 'string' || !ENGINES.has(m.engine as CartridgeEngine)) {
    errors.push('engine must be llama_cpp|litert|mlx|onnx|webgpu');
  }
  if (m.params_billions !== undefined) {
    if (
      typeof m.params_billions !== 'number' ||
      !Number.isFinite(m.params_billions) ||
      m.params_billions < 0.01 ||
      m.params_billions > 120
    ) {
      errors.push('params_billions must be a number between 0.01 and 120');
    }
  }
  if (m.quantization !== undefined) {
    if (typeof m.quantization !== 'string' || !QUANT_RE.test(m.quantization)) {
      errors.push('quantization must match ^[A-Za-z0-9_.-]{2,24}$');
    }
  }
  if (m.slot_type === 'lora_persona') {
    if (typeof m.base_model_sha256 !== 'string' || !SHA256_RE.test(m.base_model_sha256)) {
      errors.push('base_model_sha256 (64 lowercase hex chars) is required when slot_type == "lora_persona"');
    }
  } else if (m.base_model_sha256 !== undefined) {
    if (typeof m.base_model_sha256 !== 'string' || !SHA256_RE.test(m.base_model_sha256)) {
      errors.push('base_model_sha256 must be 64 lowercase hex chars');
    }
  }
  if (m.weights_sha256 !== undefined && (typeof m.weights_sha256 !== 'string' || !SHA256_RE.test(m.weights_sha256))) {
    errors.push('weights_sha256 must be 64 lowercase hex chars');
  }
  if (typeof m.weights_url !== 'string' || !isAllowedWeightsUrl(m.weights_url)) {
    errors.push('weights_url must be a local LAN/Tailscale PC URL or official Hugging Face HTTPS mirror');
  }
  if (typeof m.system_prompt !== 'string' || m.system_prompt.length > 16384) {
    errors.push('system_prompt must be a string (<=16384 chars)');
  }
  if (!Array.isArray(m.tool_definitions)) {
    errors.push('tool_definitions must be an array');
  } else {
    for (let i = 0; i < m.tool_definitions.length; i++) {
      const td = m.tool_definitions[i] as Record<string, unknown>;
      if (!td || typeof td !== 'object' || typeof td.name !== 'string' || !td.name.trim() || typeof td.description !== 'string' || !td.description.trim()) {
        errors.push(`tool_definitions[${i}] must have non-empty name and description`);
      }
    }
  }
  if (typeof m.ui_skin_ref !== 'string' || !m.ui_skin_ref.trim()) {
    errors.push('ui_skin_ref must be a non-empty string');
  }
  if (typeof m.thermal_fallback_mode !== 'string' || !THERMAL_MODES.has(m.thermal_fallback_mode as ThermalFallbackMode)) {
    errors.push('thermal_fallback_mode must be drop_3d|queue_to_pc|throttle_batch');
  }
  if (m.license_isolation !== undefined && !ISOLATIONS.has(m.license_isolation as LicenseIsolation)) {
    errors.push('license_isolation must be in_process|cli|local_port');
  }

  // R4-6: License is mandatory; any GPL/AGPL (including GPLv3/AGPLv3/GNU General Public License)
  // MUST declare cli or local_port isolation.
  if (typeof m.license !== 'string' || !m.license.trim()) {
    errors.push('license is required (declare SPDX license; GPL/AGPL requires cli or local_port isolation)');
  } else if (COPYLEFT_RE.test(m.license)) {
    if (m.license_isolation !== 'cli' && m.license_isolation !== 'local_port') {
      errors.push(
        `GPL/AGPL cartridge (${m.license}) MUST declare license_isolation of "cli" or "local_port" (in-process linking forbidden)`,
      );
    }
  }

  if (errors.length > 0) {
    return { valid: false, errors };
  }
  return { valid: true, errors: [], manifest: m as unknown as CartridgeManifest };
}
