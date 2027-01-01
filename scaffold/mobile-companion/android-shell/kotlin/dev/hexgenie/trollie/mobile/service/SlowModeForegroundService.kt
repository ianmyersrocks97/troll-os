package dev.hexgenie.trollie.mobile.service

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder

/**
 * "Slow Mode" Android Foreground Service (Spec §3C).
 * Keeps uninterrupted local LLM / media generation alive when the user switches apps,
 * displaying a persistent progress notification with active slot, tokens/sec,
 * and one-tap "Cancel" / "Offload to PC" actions.
 */
class SlowModeForegroundService : Service() {
    companion object {
        const val CHANNEL_ID = "trollie_slow_mode_generation"
        const val NOTIFICATION_ID = 4042
        const val ACTION_START_OR_UPDATE = "dev.hexgenie.trollie.mobile.SLOW_MODE_UPDATE"
        const val ACTION_CANCEL_GENERATION = "dev.hexgenie.trollie.mobile.SLOW_MODE_CANCEL"
        const val ACTION_OFFLOAD_TO_PC = "dev.hexgenie.trollie.mobile.SLOW_MODE_OFFLOAD"

        const val EXTRA_SLOT_LABEL = "slot_label"
        const val EXTRA_TOKENS_PER_SEC = "tokens_per_sec"
        const val EXTRA_PROGRESS_PCT = "progress_pct"

        @Volatile
        var onCancelRequested: (() -> Unit)? = null

        @Volatile
        var onOffloadRequested: (() -> Unit)? = null
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        ensureChannel()
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        when (intent?.action) {
            ACTION_CANCEL_GENERATION -> {
                onCancelRequested?.invoke()
                stopForeground(STOP_FOREGROUND_REMOVE)
                stopSelf()
                return START_NOT_STICKY
            }
            ACTION_OFFLOAD_TO_PC -> {
                onOffloadRequested?.invoke()
                stopForeground(STOP_FOREGROUND_REMOVE)
                stopSelf()
                return START_NOT_STICKY
            }
            else -> {
                val slotLabel = intent?.getStringExtra(EXTRA_SLOT_LABEL) ?: "Slot 1 Heavy Worker"
                val tps = intent?.getFloatExtra(EXTRA_TOKENS_PER_SEC, 0f) ?: 0f
                val progress = intent?.getIntExtra(EXTRA_PROGRESS_PCT, -1) ?: -1
                val notification = buildNotification(slotLabel, tps, progress)
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                    startForeground(
                        NOTIFICATION_ID,
                        notification,
                        ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC,
                    )
                } else {
                    startForeground(NOTIFICATION_ID, notification)
                }
                // START_NOT_STICKY prevents showing a false "Running offline" notification if Android kills & restarts the process
                return START_NOT_STICKY
            }
        }
    }

    /** Android 15+ (API 35) dataSync foreground-service timeout handler: cleanly offers PC offload and stops. */
    override fun onTimeout(startId: Int, fgsType: Int) {
        onOffloadRequested?.invoke()
        stopForeground(STOP_FOREGROUND_REMOVE)
        stopSelf(startId)
    }

    private fun ensureChannel() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val nm = getSystemService(NotificationManager::class.java)
            val ch = NotificationChannel(
                CHANNEL_ID,
                "Trollie Local Generation (Slow Mode)",
                NotificationManager.IMPORTANCE_LOW,
            ).apply {
                description = "Keeps local offline LLM and media generation active in the background."
            }
            nm.createNotificationChannel(ch)
        }
    }

    private fun buildNotification(slotLabel: String, tokensPerSec: Float, progressPct: Int): Notification {
        val cancelIntent = PendingIntent.getService(
            this,
            1,
            Intent(this, SlowModeForegroundService::class.java).setAction(ACTION_CANCEL_GENERATION),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
        val offloadIntent = PendingIntent.getService(
            this,
            2,
            Intent(this, SlowModeForegroundService::class.java).setAction(ACTION_OFFLOAD_TO_PC),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )

        val builder = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            Notification.Builder(this, CHANNEL_ID)
        } else {
            @Suppress("DEPRECATION")
            Notification.Builder(this)
        }

        val speedText = if (tokensPerSec > 0f) String.format("%.1f tok/s", tokensPerSec) else "warming up…"
        builder
            .setContentTitle("Trollie Local Generation · $slotLabel")
            .setContentText("Running offline ($speedText)")
            .setSmallIcon(android.R.drawable.stat_notify_sync)
            .setOngoing(true)
            .addAction(Notification.Action.Builder(null, "Cancel", cancelIntent).build())
            .addAction(Notification.Action.Builder(null, "Offload to PC", offloadIntent).build())

        if (progressPct in 0..100) {
            builder.setProgress(100, progressPct, false)
        } else {
            builder.setProgress(0, 0, true)
        }
        return builder.build()
    }
}
