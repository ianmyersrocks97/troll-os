import Foundation
#if canImport(Network)
import Network
#endif

public struct DownstreamCatalog: Codable, Sendable {
    public let ok: Bool
    public let pcNodeId: String
    public let mdnsService: String
    public let tailscaleIp: String?
    public let cartridges: [CartridgeManifest]
    public let fastGateRulesVersion: String
    public let uiSkins: [String]

    enum CodingKeys: String, CodingKey {
        case ok
        case pcNodeId = "pc_node_id"
        case mdnsService = "mdns_service"
        case tailscaleIp = "tailscale_ip"
        case cartridges
        case fastGateRulesVersion = "fast_gate_rules_version"
        case uiSkins = "ui_skins"
    }
}

/// iOS Sovereign PC-to-Phone Sync Client (Spec §5 & §6).
/// Discovers `_trollos._tcp` over LAN via Apple Network.framework (`NWBrowser`),
/// automatically falling back to the user's configured Tailscale IP.
public final class SovereignSyncClient: @unchecked Sendable {
    public static let mdnsServiceType = "_trollos._tcp"

    private let bearerToken: String
    private let deviceId: String
    private let tailscaleFallbackBaseUrl: URL?
    private let session: URLSession

    public init(
        bearerToken: String,
        deviceId: String,
        tailscaleFallbackBaseUrl: URL? = nil,
        session: URLSession = .shared
    ) {
        self.bearerToken = bearerToken
        self.deviceId = deviceId
        self.tailscaleFallbackBaseUrl = tailscaleFallbackBaseUrl
        self.session = session
    }

    public func resolveBestEndpoint(lanCandidates: [URL], probe: (URL) async -> Bool) async -> URL? {
        var ordered = lanCandidates
        if let ts = tailscaleFallbackBaseUrl {
            ordered.append(ts)
        }
        for candidate in ordered {
            if await probe(candidate) {
                return candidate
            }
        }
        return nil
    }

    public func pullCatalog(from baseUrl: URL) async throws -> DownstreamCatalog {
        var req = URLRequest(url: baseUrl.appendingPathComponent("api/v4/sync/catalog"))
        req.httpMethod = "GET"
        req.setValue("Bearer \(bearerToken)", forHTTPHeaderField: "Authorization")
        req.setValue(deviceId, forHTTPHeaderField: "X-HG-Device-Id")
        let (data, _) = try await session.data(for: req)
        let decoded = try JSONDecoder().decode(DownstreamCatalog.self, from: data)
        let validCartridges = decoded.cartridges.filter { $0.validate().isEmpty }
        return DownstreamCatalog(
            ok: decoded.ok,
            pcNodeId: decoded.pcNodeId,
            mdnsService: decoded.mdnsService,
            tailscaleIp: decoded.tailscaleIp,
            cartridges: validCartridges,
            fastGateRulesVersion: decoded.fastGateRulesVersion,
            uiSkins: decoded.uiSkins
        )
    }

    #if canImport(Network)
    public func startMdnsBrowse(onFoundHost: @escaping @Sendable (String) -> Void) -> NWBrowser {
        let params = NWParameters()
        params.includePeerToPeer = true
        let browser = NWBrowser(for: .bonjour(type: Self.mdnsServiceType, domain: "local."), using: params)
        browser.browseResultsChangedHandler = { results, _ in
            for result in results {
                if case let .service(name, _, _, _) = result.endpoint {
                    onFoundHost(name)
                }
            }
        }
        browser.start(queue: DispatchQueue(label: "dev.hexgenie.trollie.mdns"))
        return browser
    }
    #endif
}
