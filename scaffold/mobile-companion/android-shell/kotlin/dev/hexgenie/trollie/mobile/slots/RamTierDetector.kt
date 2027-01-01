package dev.hexgenie.trollie.mobile.slots

import android.app.ActivityManager
import android.content.Context

enum class RamTier(
    val label: String,
    val maxParamsB: Double,
    val maxCtx: Int,
    val maxSlot1VramMb: Int,
    val allowConcurrentSlot2: Boolean,
) {
    TIER_A("Tier A (4-6 GB RAM)", 2.0, 2048, 1800, false),
    TIER_B("Tier B (8 GB RAM)", 3.0, 4096, 3200, false),
    TIER_C("Tier C (12 GB+ RAM)", 8.0, 8192, 5600, true),
}

data class DeviceRamSnapshot(
    val tier: RamTier,
    val totalRamBytes: Long,
    val availRamBytes: Long,
    val lowMemory: Boolean,
)

/**
 * Hardware-Aware RAM Auto-Tier Detector using Android ActivityManager.getMemoryInfo().
 */
object RamTierDetector {
    private const val BYTES_PER_GB = 1024.0 * 1024.0 * 1024.0

    fun classifyTotalBytes(totalBytes: Long): RamTier {
        val gb = totalBytes / BYTES_PER_GB
        return when {
            gb >= 11.0 -> RamTier.TIER_C
            gb >= 7.0 -> RamTier.TIER_B
            else -> RamTier.TIER_A
        }
    }

    fun inspect(context: Context): DeviceRamSnapshot {
        val am = context.getSystemService(Context.ACTIVITY_SERVICE) as ActivityManager
        val info = ActivityManager.MemoryInfo()
        am.getMemoryInfo(info)
        return DeviceRamSnapshot(
            tier = classifyTotalBytes(info.totalMem),
            totalRamBytes = info.totalMem,
            availRamBytes = info.availMem,
            lowMemory = info.lowMemory,
        )
    }
}
