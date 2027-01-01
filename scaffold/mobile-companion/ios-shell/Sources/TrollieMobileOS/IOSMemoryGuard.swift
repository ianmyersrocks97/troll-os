import Foundation
#if canImport(Darwin)
import Darwin
#endif

public struct IOSMemoryBudget: Equatable, Sendable {
    public let physicalRamMb: Int
    public let jetsamSafeCeilingMb: Int
    public let currentlyAvailableMb: Int
    public let maxCtx: Int
    public let allowConcurrentSlot2: Bool
}

/// Strict iOS Jetsam & Background-Suspension Guardrail (Spec §2 Tier 3).
/// - Respects Apple's ~50-60% physical RAM Jetsam kill boundary (capped at 55% safe working budget).
/// - Uses `os_proc_available_memory()` on iOS to detect remaining dirty memory headroom before loading weights.
/// - Intentionally omits ALL Android-only process-management APIs (zero privileged background termination).
public struct IOSMemoryGuard: Sendable {
    public static let safeJetsamFraction: Double = 0.55

    public static func inspectBudget(
        physicalBytes: UInt64 = ProcessInfo.processInfo.physicalMemory,
        availableProcBytes: UInt64? = nil
    ) -> IOSMemoryBudget {
        let physicalMb = max(2048, Int(physicalBytes / (1024 * 1024)))
        let ceilingMb = Int(Double(physicalMb) * safeJetsamFraction)

        let availMb: Int
        if let explicit = availableProcBytes {
            availMb = Int(explicit / (1024 * 1024))
        } else {
            #if os(iOS)
            availMb = Int(os_proc_available_memory() / (1024 * 1024))
            #else
            availMb = ceilingMb
            #endif
        }

        let maxCtx = physicalMb >= 8192 ? 4096 : 2048
        let allowConcurrentSlot2 = physicalMb >= 10240
        return IOSMemoryBudget(
            physicalRamMb: physicalMb,
            jetsamSafeCeilingMb: ceilingMb,
            currentlyAvailableMb: min(availMb, ceilingMb),
            maxCtx: maxCtx,
            allowConcurrentSlot2: allowConcurrentSlot2
        )
    }

    public static func canSafelyAllocate(estimatedVramMb: Int, currentActiveMb: Int, budget: IOSMemoryBudget) -> Bool {
        let projected = currentActiveMb + estimatedVramMb
        // Keep 256 MB safety buffer below iOS Jetsam kill ceiling
        return projected + 256 <= budget.jetsamSafeCeilingMb && estimatedVramMb + 256 <= budget.currentlyAvailableMb
    }
}
