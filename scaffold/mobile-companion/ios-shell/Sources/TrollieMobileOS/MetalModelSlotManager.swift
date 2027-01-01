import Foundation

public enum MetalSlotError: Error, Equatable {
    case unsupportedEngine(CartridgeEngine)
    case jetsamBudgetExceeded(requestedMb: Int, ceilingMb: Int)
    case loraBaseMismatch
    case missingBaseModel
}

public protocol MetalInferenceBackend: Sendable {
    func load(slot: Int, cartridge: CartridgeManifest, lockedCtx: Int) async throws
    func unload(slot: Int) async
    func applyLora(slot: Int, lora: CartridgeManifest) async throws
    func clearLora(slot: Int) async
}

/// Tier 3 Native iOS 3-Slot Local Scheduler for Apple Metal / MLX / llama.cpp (Spec §2 & §4).
/// Strictly respects iOS Jetsam RAM limits and background suspension (immediately unloads
/// non-pinned heavy slots when iOS suspends the app to the background).
public actor MetalModelSlotManager {
    private let backend: MetalInferenceBackend
    private var budgetProvider: @Sendable () -> IOSMemoryBudget

    private var slot0: CartridgeManifest?
    private var slot1: CartridgeManifest?
    private var slot1Lora: CartridgeManifest?
    private var slot2: CartridgeManifest?

    public init(
        backend: MetalInferenceBackend,
        budgetProvider: @escaping @Sendable () -> IOSMemoryBudget = { IOSMemoryGuard.inspectBudget() }
    ) {
        self.backend = backend
        self.budgetProvider = budgetProvider
    }

    public func currentActiveVramMb() -> Int {
        (slot0?.estimatedVramMb ?? 0)
            + (slot1?.estimatedVramMb ?? 0)
            + (slot1Lora?.estimatedVramMb ?? 0)
            + (slot2?.estimatedVramMb ?? 0)
    }

    public func loadOrchestrator(_ cartridge: CartridgeManifest) async throws -> Int {
        try assertIosEngine(cartridge.engine)
        let budget = budgetProvider()
        if slot0 != nil {
            await backend.unload(slot: 0)
            slot0 = nil
        }
        guard IOSMemoryGuard.canSafelyAllocate(
            estimatedVramMb: cartridge.estimatedVramMb,
            currentActiveMb: currentActiveVramMb(),
            budget: budget
        ) else {
            throw MetalSlotError.jetsamBudgetExceeded(
                requestedMb: cartridge.estimatedVramMb,
                ceilingMb: budget.jetsamSafeCeilingMb
            )
        }
        let lockedCtx = min(cartridge.recommendedCtx, budget.maxCtx)
        try await backend.load(slot: 0, cartridge: cartridge, lockedCtx: lockedCtx)
        slot0 = cartridge
        return lockedCtx
    }

    public func loadHeavyWorker(_ cartridge: CartridgeManifest) async throws -> Int {
        try assertIosEngine(cartridge.engine)
        let budget = budgetProvider()
        await unloadSlot1()

        guard IOSMemoryGuard.canSafelyAllocate(
            estimatedVramMb: cartridge.estimatedVramMb,
            currentActiveMb: currentActiveVramMb(),
            budget: budget
        ) else {
            throw MetalSlotError.jetsamBudgetExceeded(
                requestedMb: cartridge.estimatedVramMb,
                ceilingMb: budget.jetsamSafeCeilingMb
            )
        }
        let lockedCtx = min(cartridge.recommendedCtx, budget.maxCtx)
        try await backend.load(slot: 1, cartridge: cartridge, lockedCtx: lockedCtx)
        slot1 = cartridge
        return lockedCtx
    }

    public func hotSwapLoraPersona(_ lora: CartridgeManifest) async throws {
        guard let base = slot1, base.slotType == .heavyWorker else {
            throw MetalSlotError.missingBaseModel
        }
        guard let loraSha = lora.baseModelSha256, let baseSha = base.weightsSha256, loraSha == baseSha else {
            throw MetalSlotError.loraBaseMismatch
        }
        if slot1Lora != nil {
            await backend.clearLora(slot: 1)
            slot1Lora = nil
        }
        try await backend.applyLora(slot: 1, lora: lora)
        slot1Lora = lora
    }

    public func runMicroVerifier<T: Sendable>(
        _ verifier: CartridgeManifest,
        audit: @Sendable (Int) async throws -> T
    ) async throws -> T {
        try assertIosEngine(verifier.engine)
        let budget = budgetProvider()
        if !budget.allowConcurrentSlot2 && slot1 != nil {
            await unloadSlot1()
        }
        guard IOSMemoryGuard.canSafelyAllocate(
            estimatedVramMb: verifier.estimatedVramMb,
            currentActiveMb: currentActiveVramMb(),
            budget: budget
        ) else {
            throw MetalSlotError.jetsamBudgetExceeded(
                requestedMb: verifier.estimatedVramMb,
                ceilingMb: budget.jetsamSafeCeilingMb
            )
        }
        let lockedCtx = min(verifier.recommendedCtx, budget.maxCtx)
        try await backend.load(slot: 2, cartridge: verifier, lockedCtx: lockedCtx)
        slot2 = verifier
        do {
            let result = try await audit(lockedCtx)
            await backend.unload(slot: 2)
            slot2 = nil
            return result
        } catch {
            await backend.unload(slot: 2)
            slot2 = nil
            throw error
        }
    }

    /// Invoked on `UIApplication.didEnterBackgroundNotification` to prevent iOS Jetsam eviction.
    public func handleBackgroundSuspension() async {
        await unloadSlot1()
        if slot2 != nil {
            await backend.unload(slot: 2)
            slot2 = nil
        }
    }

    public func activeIds() -> (slot0: String?, slot1: String?, lora: String?, slot2: String?) {
        (slot0?.id, slot1?.id, slot1Lora?.id, slot2?.id)
    }

    private func unloadSlot1() async {
        if slot1Lora != nil {
            await backend.clearLora(slot: 1)
            slot1Lora = nil
        }
        if slot1 != nil {
            await backend.unload(slot: 1)
            slot1 = nil
        }
    }

    private func assertIosEngine(_ engine: CartridgeEngine) throws {
        switch engine {
        case .mlx, .llamaCpp, .onnx:
            return
        case .litert, .webgpu:
            throw MetalSlotError.unsupportedEngine(engine)
        }
    }
}
