package dev.hexgenie.trollie.mobile.perf

import android.content.Context
import android.os.Build
import android.os.PerformanceHintManager
import android.os.PowerManager
import java.util.concurrent.Executors
import java.util.concurrent.ScheduledFuture
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean

enum class ThermalTier {
    UNSUPPORTED,
    NOMINAL,
    LIGHT,    // headroom > 0.85 -> 30 FPS + reduce background polling
    MODERATE, // headroom > 0.95 -> pause 2.5D/3D, drop to lightweight 2D card view
    SEVERE,   // headroom > 1.00 -> throttle token batch size / offer Home PC offload
}

data class ThermalAction(
    val tier: ThermalTier,
    val headroom: Float,
    val maxFps: Int,
    val pause3DCardMode: Boolean,
    val throttleBatchSize: Int,
    val offerPcOffload: Boolean,
)

/**
 * Android Dynamic Performance Framework (ADPF) + Thermal Headroom Controller (Spec §3A).
 * - Initializes PerformanceHintManager.createHintSession(tids, targetDurationNanos) for active
 *   compute threads (Whisper/voice, llama.cpp inference, 2.5D/3D render) and reports actual work.
 * - Polls PowerManager.getThermalHeadroom(0) STRICTLY on a single dedicated thread and NO MORE
 *   THAN ONCE EVERY 10 SECONDS (preventing NaN returns).
 * - Detects 0 / NaN on first sample -> marks Thermal API unsupported and skips polling.
 */
class AdpfController(
    context: Context,
    private val onThermalAction: (ThermalAction) -> Unit,
) {
    private val appContext = context.applicationContext
    private val powerManager = appContext.getSystemService(Context.POWER_SERVICE) as PowerManager
    private val hintManager: PerformanceHintManager? =
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            appContext.getSystemService(PerformanceHintManager::class.java)
        } else {
            null
        }

    private var hintSession: PerformanceHintManager.Session? = null
    private val singleThermalThread = Executors.newSingleThreadScheduledExecutor { r ->
        Thread(r, "trollie-adpf-thermal").apply { isDaemon = true }
    }
    private var pollFuture: ScheduledFuture<*>? = null
    private val thermalSupported = AtomicBoolean(true)
    private val firstSampleChecked = AtomicBoolean(false)
    @Volatile
    private var lastPollElapsedMs: Long = 0L

    fun startHintSession(computeTids: IntArray, targetWorkDurationNanos: Long): Boolean {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.S || hintManager == null || computeTids.isEmpty()) {
            return false
        }
        closeHintSession()
        hintSession = hintManager.createHintSession(computeTids, targetWorkDurationNanos)
        return hintSession != null
    }

    fun reportActualWorkDuration(actualDurationNanos: Long) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S && actualDurationNanos > 0L) {
            hintSession?.reportActualWorkDuration(actualDurationNanos)
        }
    }

    fun closeHintSession() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            hintSession?.close()
            hintSession = null
        }
    }

    /**
     * Begins single-threaded thermal headroom polling strictly capped at >= 10 seconds cadence.
     */
    fun startThermalPolling(intervalSeconds: Long = 10L) {
        val safeSeconds = maxOf(10L, intervalSeconds)
        stopThermalPolling()
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.R) {
            thermalSupported.set(false)
            onThermalAction(ThermalAction(ThermalTier.UNSUPPORTED, Float.NaN, 60, false, 64, false))
            return
        }
        pollFuture = singleThermalThread.scheduleAtFixedRate(
            { pollThermalOnceOnDedicatedThread() },
            0L,
            safeSeconds,
            TimeUnit.SECONDS,
        )
    }

    fun stopThermalPolling() {
        pollFuture?.cancel(false)
        pollFuture = null
    }

    fun shutdown() {
        stopThermalPolling()
        closeHintSession()
        singleThermalThread.shutdownNow()
    }

    private fun pollThermalOnceOnDedicatedThread() {
        if (!thermalSupported.get() || Build.VERSION.SDK_INT < Build.VERSION_CODES.R) return
        val now = android.os.SystemClock.elapsedRealtime()
        if (lastPollElapsedMs != 0L && (now - lastPollElapsedMs) < 10_000L) return
        lastPollElapsedMs = now

        val headroom = try {
            powerManager.getThermalHeadroom(0)
        } catch (_: Throwable) {
            Float.NaN
        }

        if (firstSampleChecked.compareAndSet(false, true)) {
            if (headroom.isNaN() || headroom <= 0f) {
                thermalSupported.set(false)
                stopThermalPolling()
                onThermalAction(ThermalAction(ThermalTier.UNSUPPORTED, headroom, 60, false, 64, false))
                return
            }
        }
        if (headroom.isNaN() || headroom < 0f) return

        val action = when {
            headroom > 1.0f -> ThermalAction(ThermalTier.SEVERE, headroom, 15, true, 8, true)
            headroom > 0.95f -> ThermalAction(ThermalTier.MODERATE, headroom, 30, true, 32, false)
            headroom > 0.85f -> ThermalAction(ThermalTier.LIGHT, headroom, 30, false, 48, false)
            else -> ThermalAction(ThermalTier.NOMINAL, headroom, 60, false, 64, false)
        }
        onThermalAction(action)
    }
}
