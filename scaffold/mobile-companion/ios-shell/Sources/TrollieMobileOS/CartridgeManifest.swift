import Foundation

public enum CartridgeSlotType: String, Codable, Sendable {
    case orchestrator
    case heavyWorker = "heavy_worker"
    case loraPersona = "lora_persona"
    case microVerifier = "micro_verifier"
    case mediaWorker = "media_worker"
}

public enum CartridgeEngine: String, Codable, Sendable {
    case llamaCpp = "llama_cpp"
    case litert
    case mlx
    case onnx
    case webgpu
}

public enum ThermalFallbackMode: String, Codable, Sendable {
    case drop3D = "drop_3d"
    case queueToPC = "queue_to_pc"
    case throttleBatch = "throttle_batch"
}

public enum LicenseIsolation: String, Codable, Sendable {
    case inProcess = "in_process"
    case cli
    case localPort = "local_port"
}

public struct CartridgeToolDefinition: Codable, Equatable, Sendable {
    public let name: String
    public let description: String
    public let parameters: [String: String]?
    public let requiresApproval: Bool?

    enum CodingKeys: String, CodingKey {
        case name
        case description
        case parameters
        case requiresApproval = "requires_approval"
    }
}

/// Strict Swift counterpart to `shared/cartridge.schema.json`.
public struct CartridgeManifest: Codable, Equatable, Sendable {
    public let schemaVersion: String
    public let id: String
    public let name: String
    public let version: String
    public let slotType: CartridgeSlotType
    public let minRamGb: Double
    public let estimatedVramMb: Int
    public let recommendedCtx: Int
    public let engine: CartridgeEngine
    public let paramsBillions: Double?
    public let quantization: String?
    public let baseModelSha256: String?
    public let weightsSha256: String?
    public let weightsUrl: String
    public let systemPrompt: String
    public let toolDefinitions: [CartridgeToolDefinition]
    public let uiSkinRef: String
    public let thermalFallbackMode: ThermalFallbackMode
    public let license: String?
    public let licenseIsolation: LicenseIsolation?

    enum CodingKeys: String, CodingKey {
        case schemaVersion = "schema_version"
        case id
        case name
        case version
        case slotType = "slot_type"
        case minRamGb = "min_ram_gb"
        case estimatedVramMb = "estimated_vram_mb"
        case recommendedCtx = "recommended_ctx"
        case engine
        case paramsBillions = "params_billions"
        case quantization
        case baseModelSha256 = "base_model_sha256"
        case weightsSha256 = "weights_sha256"
        case weightsUrl = "weights_url"
        case systemPrompt = "system_prompt"
        case toolDefinitions = "tool_definitions"
        case uiSkinRef = "ui_skin_ref"
        case thermalFallbackMode = "thermal_fallback_mode"
        case license
        case licenseIsolation = "license_isolation"
    }

    public func validate() -> [String] {
        var errors: [String] = []
        if schemaVersion != "1.0" {
            errors.append("schema_version must be 1.0")
        }
        if id.isEmpty || id.count > 64 || id.range(of: "^[a-z0-9][a-z0-9._-]{1,63}$", options: .regularExpression) == nil {
            errors.append("id must match ^[a-z0-9][a-z0-9._-]{1,63}$")
        }
        if name.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty || name.count > 120 {
            errors.append("name must be 1..120 characters")
        }
        if minRamGb < 1 || minRamGb > 128 {
            errors.append("min_ram_gb must be between 1 and 128")
        }
        if estimatedVramMb < 16 || estimatedVramMb > 65536 {
            errors.append("estimated_vram_mb must be between 16 and 65536")
        }
        if recommendedCtx < 256 || recommendedCtx > 131072 {
            errors.append("recommended_ctx must be between 256 and 131072")
        }
        if let pb = paramsBillions, (pb < 0.01 || pb > 120.0) {
            errors.append("params_billions must be between 0.01 and 120")
        }
        if slotType == .loraPersona {
            let sha = baseModelSha256 ?? ""
            if sha.count != 64 || sha.range(of: "^[a-f0-9]{64}$", options: .regularExpression) == nil {
                errors.append("base_model_sha256 (64 hex chars) is required for lora_persona")
            }
        }
        if let wsha = weightsSha256 {
            if wsha.count != 64 || wsha.range(of: "^[a-f0-9]{64}$", options: .regularExpression) == nil {
                errors.append("weights_sha256 must be 64 lowercase hex chars")
            }
        }
        if !Self.isAllowedWeightsUrl(weightsUrl) {
            errors.append("weights_url must be a private LAN/Tailscale HTTPS URL or Hugging Face mirror")
        }
        // R4-6: License is mandatory; catch GPLv3 / AGPLv3 / GPL3 / GNU General Public License
        let cleanLic = (license ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        if cleanLic.isEmpty {
            errors.append("license is required")
        } else if cleanLic.range(
            of: "(?:(?:^|[^a-z])a?gpl(?:$|[^a-z]|v?\\d)|(?:gnu\\s+)?(?:affero\\s+)?general\\s+public\\s+licen[cs]e)",
            options: [.regularExpression, .caseInsensitive]
        ) != nil {
            if licenseIsolation != .cli && licenseIsolation != .localPort {
                errors.append("GPL/AGPL cartridge must declare cli or local_port license_isolation")
            }
        }
        return errors
    }

    public static func isAllowedWeightsUrl(_ raw: String) -> Bool {
        guard let url = URL(string: raw), let scheme = url.scheme?.lowercased(), let host = url.host?.lowercased() else {
            return false
        }
        if url.user != nil || url.password != nil {
            return false
        }
        if host == "0.0.0.0" || host == "::" || host == "[::]" {
            return false
        }
        if host == "localhost" || host == "127.0.0.1" {
            return scheme == "http" || scheme == "https"
        }
        guard scheme == "https" else { return false }
        if host == "huggingface.co" || host.hasSuffix(".huggingface.co") || host == "hf.co" {
            return true
        }
        if host.hasSuffix(".local") || host.hasSuffix(".ts.net") {
            return true
        }
        // R4-12: Validate EVERY dot-separated label is strictly an integer 0..255 so 10.0.0.1.evil.com is rejected!
        let rawParts = host.split(separator: ".", omittingEmptySubsequences: false)
        if rawParts.count == 4 {
            let parts = rawParts.compactMap { Int($0) }
            if parts.count == 4 && parts.allSatisfy({ (0...255).contains($0) }) {
                if parts[0] == 10 { return true }
                if parts[0] == 192 && parts[1] == 168 { return true }
                if parts[0] == 172 && (16...31).contains(parts[1]) { return true }
                if parts[0] == 100 && (64...127).contains(parts[1]) { return true }
            }
        }
        return false
    }
}
