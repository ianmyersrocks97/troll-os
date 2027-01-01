import XCTest
@testable import TrollieMobileOS

final class MockMetalBackend: MetalInferenceBackend, @unchecked Sendable {
    var ops: [String] = []
    func load(slot: Int, cartridge: CartridgeManifest, lockedCtx: Int) async throws {
        ops.append("load:\(slot):\(cartridge.id):\(lockedCtx)")
    }
    func unload(slot: Int) async {
        ops.append("unload:\(slot)")
    }
    func applyLora(slot: Int, lora: CartridgeManifest) async throws {
        ops.append("lora_on:\(slot):\(lora.id)")
    }
    func clearLora(slot: Int) async {
        ops.append("lora_off:\(slot)")
    }
}

final class TrollieMobileOSTests: XCTestCase {
    func testCartridgeManifestValidationAndJetsamBudget() async throws {
        let sha = String(repeating: "a", count: 64)
        let base = CartridgeManifest(
            schemaVersion: "1.0",
            id: "ios-mlx-3b",
            name: "MLX 3B Q4",
            version: "1.0.0",
            slotType: .heavyWorker,
            minRamGb: 6,
            estimatedVramMb: 2100,
            recommendedCtx: 4096,
            engine: .mlx,
            paramsBillions: 3.0,
            quantization: "Q4",
            baseModelSha256: nil,
            weightsSha256: sha,
            weightsUrl: "https://100.77.12.4:8843/mlx-3b.safetensors",
            systemPrompt: "Trollie iOS",
            toolDefinitions: [],
            uiSkinRef: "default",
            thermalFallbackMode: .drop3D,
            license: "Apache-2.0",
            licenseIsolation: .inProcess
        )
        XCTAssertEqual(base.validate(), [])

        // 6 GB iPhone -> 55% Jetsam ceiling (~3379 MB) allows 2100 MB, refuses 3200 MB
        let budget6Gb = IOSMemoryGuard.inspectBudget(
            physicalBytes: 6 * 1024 * 1024 * 1024,
            availableProcBytes: 3000 * 1024 * 1024
        )
        XCTAssertTrue(IOSMemoryGuard.canSafelyAllocate(estimatedVramMb: 2100, currentActiveMb: 0, budget: budget6Gb))
        XCTAssertFalse(IOSMemoryGuard.canSafelyAllocate(estimatedVramMb: 3200, currentActiveMb: 0, budget: budget6Gb))

        let backend = MockMetalBackend()
        let mgr = MetalModelSlotManager(backend: backend, budgetProvider: { budget6Gb })
        let ctx = try await mgr.loadHeavyWorker(base)
        XCTAssertEqual(ctx, 2048)

        await mgr.handleBackgroundSuspension()
        let ids = await mgr.activeIds()
        XCTAssertNil(ids.slot1)
    }
}
