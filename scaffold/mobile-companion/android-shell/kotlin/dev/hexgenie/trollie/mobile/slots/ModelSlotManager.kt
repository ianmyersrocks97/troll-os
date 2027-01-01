package dev.hexgenie.trollie.mobile.slots

import java.util.concurrent.locks.ReentrantLock
import kotlin.concurrent.withLock

enum class SlotType {
    ORCHESTRATOR,
    HEAVY_WORKER,
    LORA_PERSONA,
    MICRO_VERIFIER,
    MEDIA_WORKER,
}

data class LocalCartridgeSpec(
    val id: String,
    val slotType: SlotType,
    val localWeightsPath: String,
    val minRamGb: Double,
    val estimatedVramMb: Int,
    val recommendedCtx: Int,
    val weightsSha256: String? = null,
    val baseModelSha256: String? = null,
    val paramsBillions: Double? = null,
)

/**
 * Native Android 3-Slot Local Model Memory Scheduler (Spec §4):
 * - Slot 0 (Pinned Orchestrator 0.35B-1B Q4): Resident in C++ native heap.
 * - Slot 1 (Exclusive Swappable Heavy Worker): Only ONE heavy worker in RAM at a time;
 *   hot-swaps LoRA adapters in text mode after SHA-256 verification; fully unloads text LLM
 *   before switching to cross-modality VLM / Video generation (MEDIA_WORKER).
 * - Slot 2 (On-Demand Micro-Verifier): On Tier A/B devices, unloads Slot 1 first, runs audit,
 *   and immediately frees Slot 2 in a `finally` block.
 */
class ModelSlotManager(
    private val ramTier: RamTier,
    private val runtime: NativeSlotRuntime,
    private val useVulkanGpu: Boolean = true,
) {
    private val lock = ReentrantLock()
    private var slot0: LocalCartridgeSpec? = null
    private var slot1: LocalCartridgeSpec? = null
    private var slot1Lora: LocalCartridgeSpec? = null
    private var slot2: LocalCartridgeSpec? = null

    fun loadOrchestrator(spec: LocalCartridgeSpec): Int = lock.withLock {
        require(spec.slotType == SlotType.ORCHESTRATOR) { "Slot 0 requires ORCHESTRATOR" }
        require((spec.paramsBillions ?: 0.8) <= 1.2) { "Slot 0 must stay <= 1.2B Q4" }
        val lockedCtx = minOf(spec.recommendedCtx, ramTier.maxCtx)
        slot0?.let { runtime.unloadSlot(0) }
        check(runtime.loadSlot(0, spec.localWeightsPath, lockedCtx, 99, useVulkanGpu)) {
            "Failed to load Slot 0 orchestrator ${spec.id}"
        }
        slot0 = spec
        lockedCtx
    }

    fun loadHeavyWorker(spec: LocalCartridgeSpec): Int = lock.withLock {
        require(spec.slotType == SlotType.HEAVY_WORKER || spec.slotType == SlotType.MEDIA_WORKER) {
            "Slot 1 requires HEAVY_WORKER or MEDIA_WORKER"
        }
        val tierMinGb = when (ramTier) {
            RamTier.TIER_A -> 6.0
            RamTier.TIER_B -> 8.0
            RamTier.TIER_C -> 12.0
        }
        check(spec.minRamGb <= tierMinGb + 0.5) {
            "Cartridge ${spec.id} requires ${spec.minRamGb} GB RAM, exceeding ${ramTier.label}; queue to Home PC."
        }
        spec.paramsBillions?.let { pb ->
            check(pb <= ramTier.maxParamsB) {
                "Cartridge ${spec.id} (${pb}B) exceeds ${ramTier.label} cap (${ramTier.maxParamsB}B); queue to Home PC."
            }
        }
        check(spec.estimatedVramMb <= ramTier.maxSlot1VramMb) {
            "Cartridge ${spec.id} (${spec.estimatedVramMb} MB) exceeds ${ramTier.label} cap; queue to Home PC."
        }
        val lockedCtx = minOf(spec.recommendedCtx, ramTier.maxCtx)

        // Enforce strict Slot 1 exclusivity & complete cross-modality unload
        unloadSlot1Locked()

        check(runtime.loadSlot(1, spec.localWeightsPath, lockedCtx, 99, useVulkanGpu)) {
            "Failed to load Slot 1 worker ${spec.id}"
        }
        slot1 = spec
        lockedCtx
    }

    fun hotSwapLoraPersona(lora: LocalCartridgeSpec, scale: Float = 1.0f) = lock.withLock {
        require(lora.slotType == SlotType.LORA_PERSONA) { "Expected LORA_PERSONA" }
        val base = slot1 ?: error("No active Slot 1 text base LLM loaded")
        require(base.slotType == SlotType.HEAVY_WORKER) { "LoRA hot-swap requires text HEAVY_WORKER in Slot 1" }
        require(!lora.baseModelSha256.isNullOrBlank() && lora.baseModelSha256 == base.weightsSha256) {
            "LoRA base_model_sha256 does not match active Slot 1 base model"
        }
        slot1Lora?.let { runtime.clearLora(1) }
        check(runtime.applyLora(1, lora.localWeightsPath, scale)) { "Failed to apply LoRA ${lora.id}" }
        slot1Lora = lora
    }

    fun unloadHeavyWorker() = lock.withLock {
        unloadSlot1Locked()
    }

    fun <T> runWithMicroVerifier(verifier: LocalCartridgeSpec, block: (lockedCtx: Int) -> T): T = lock.withLock {
        require(verifier.slotType == SlotType.MICRO_VERIFIER) { "Slot 2 requires MICRO_VERIFIER" }
        if (!ramTier.allowConcurrentSlot2 && slot1 != null) {
            unloadSlot1Locked()
        }
        val lockedCtx = minOf(verifier.recommendedCtx, ramTier.maxCtx)
        check(runtime.loadSlot(2, verifier.localWeightsPath, lockedCtx, 99, useVulkanGpu)) {
            "Failed to load Slot 2 Micro-Verifier ${verifier.id}"
        }
        slot2 = verifier
        try {
            block(lockedCtx)
        } finally {
            runtime.unloadSlot(2)
            slot2 = null
        }
    }

    fun activeSlotIds(): Triple<String?, String?, String?> = lock.withLock {
        Triple(slot0?.id, slot1?.id, slot2?.id)
    }

    fun activeLoraId(): String? = lock.withLock { slot1Lora?.id }

    private fun unloadSlot1Locked() {
        slot1Lora?.let {
            runtime.clearLora(1)
            slot1Lora = null
        }
        slot1?.let {
            runtime.unloadSlot(1)
            slot1 = null
        }
    }
}
