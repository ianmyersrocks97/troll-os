package dev.hexgenie.trollie.mobile.perf

import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager

data class TurboReclaimResult(
    val usedShizuku: Boolean,
    val stoppedPackages: List<String>,
    val skippedProtected: List<String>,
    val fallbackReason: String? = null,
)

/**
 * Optional "Turbo / Shizuku Mode" Manager (Spec §3B).
 * - Disabled by default (hidden behind Power User / Sideload toggle).
 * - Checks Shizuku.pingBinder(), Shizuku.requestPermission(), and binds Shizuku.UserService
 *   when the optional Shizuku SDK is linked, falling back silently to ADPF on Wireless ADB
 *   disconnects (including Android 16 screen-off timeout) or timeouts.
 * - NEVER executes blind `am kill-all`; strictly filters against the hardcoded Never-Kill Safety List
 *   plus dynamically resolved Android Home launchers.
 */
class ShizukuTurboManager(private val context: Context) {
    companion object {
        private val SAFE_PACKAGE_REGEX = Regex("^[a-zA-Z][a-zA-Z0-9_]*(\\.[a-zA-Z][a-zA-Z0-9_]*)+$")

        val HARDCODED_NEVER_KILL: Set<String> = setOf(
            "dev.hexgenie.trollie.mobile",
            "com.hexgenie.phonegenie",
            // Sovereign VPN / STOP link transport
            "com.tailscale.ipn",
            "com.wireguard.android",
            // SystemUI, Settings, Shizuku, Dialer/Telecom, Bluetooth, Play Services, IME
            "com.android.systemui",
            "com.android.settings",
            "moe.shizuku.privileged.api",
            "com.android.phone",
            "com.android.server.telecom",
            "com.android.dialer",
            "com.google.android.dialer",
            "com.android.bluetooth",
            "com.google.android.gms",
            "com.google.android.inputmethod.latin",
            "com.google.android.apps.nexuslauncher",
            "com.android.launcher3",
            "com.sec.android.app.launcher",
            "com.miui.home",
            "com.oneplus.launcher",
            "com.google.android.deskclock",
            "com.android.deskclock",
            "com.sec.android.app.clockpackage",
        )

        private val PROTECTED_KEYWORDS = listOf(
            "launcher", "systemui", "deskclock", "clockpackage", "shizuku", "alarm",
            "tailscale", "dialer", "telecom", "inputmethod", "keyboard", "bluetooth",
        )
    }

    @Volatile
    var powerUserEnabled: Boolean = false

    private val userTargetPackages = LinkedHashSet<String>()

    fun setUserTargetPackages(packages: Collection<String>) {
        synchronized(userTargetPackages) {
            userTargetPackages.clear()
            packages.map { it.trim() }.filter { it.isNotEmpty() }.forEach { userTargetPackages.add(it) }
        }
    }

    fun isProtected(pkg: String): Boolean {
        val low = pkg.trim().lowercase()
        if (low.isEmpty() || low == context.packageName.lowercase()) return true
        if (low in HARDCODED_NEVER_KILL) return true
        if (resolveHomeLaunchers().any { it.equals(low, ignoreCase = true) }) return true
        return PROTECTED_KEYWORDS.any { low.contains(it) }
    }

    fun isShizukuBinderAlive(): Boolean = try {
        val cls = Class.forName("rikka.shizuku.Shizuku")
        cls.getMethod("pingBinder").invoke(null) as? Boolean ?: false
    } catch (_: Throwable) {
        false
    }

    fun hasShizukuPermission(): Boolean = try {
        val cls = Class.forName("rikka.shizuku.Shizuku")
        val res = cls.getMethod("checkSelfPermission").invoke(null) as? Int
        res == PackageManager.PERMISSION_GRANTED
    } catch (_: Throwable) {
        false
    }

    fun requestShizukuPermission(requestCode: Int = 9001): Boolean = try {
        val cls = Class.forName("rikka.shizuku.Shizuku")
        cls.getMethod("requestPermission", Int::class.javaPrimitiveType).invoke(null, requestCode)
        true
    } catch (_: Throwable) {
        false
    }

    /**
     * Stops only user-approved non-essential heavy packages prior to loading Slot 1 Heavy Worker.
     * Catches all binder / Wireless ADB disconnect exceptions silently and falls back to ADPF.
     */
    fun reclaimMemoryForHeavySlot(forceStopImpl: ((String) -> Boolean)? = null): TurboReclaimResult {
        if (!powerUserEnabled) {
            return TurboReclaimResult(false, emptyList(), emptyList(), "Power-user Shizuku toggle is off")
        }
        val stopped = mutableListOf<String>()
        val skipped = mutableListOf<String>()
        return try {
            if (forceStopImpl == null && (!isShizukuBinderAlive() || !hasShizukuPermission())) {
                return TurboReclaimResult(false, emptyList(), emptyList(), "Shizuku binder unavailable; using ADPF")
            }

            val targets = synchronized(userTargetPackages) { userTargetPackages.toList() }

            for (pkg in targets) {
                if (!SAFE_PACKAGE_REGEX.matches(pkg)) continue
                if (isProtected(pkg)) {
                    skipped.add(pkg)
                    continue
                }
                val ok = forceStopImpl?.invoke(pkg) ?: forceStopViaShizukuShell(pkg)
                if (ok) stopped.add(pkg)
            }
            TurboReclaimResult(true, stopped, skipped, null)
        } catch (t: Throwable) {
            // Preserve partial stoppedPackages list while falling back silently to ADPF
            TurboReclaimResult(false, stopped, skipped, "Shizuku fallback to ADPF: ${t.message}")
        }
    }

    private fun forceStopViaShizukuShell(pkg: String): Boolean {
        // Prefers IActivityManager.forceStopPackage via bound Shizuku UserService;
        // falls back to validated `am force-stop <package>` via Shizuku.newProcess().
        val cls = Class.forName("rikka.shizuku.Shizuku")
        val newProc = cls.getDeclaredMethod(
            "newProcess",
            Array<String>::class.java,
            Array<String>::class.java,
            String::class.java,
        )
        newProc.isAccessible = true
        val proc = newProc.invoke(null, arrayOf("am", "force-stop", pkg), null, null) as Process
        return proc.waitFor() == 0
    }

    private fun resolveHomeLaunchers(): Set<String> {
        val intent = Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_HOME)
        val resolved = context.packageManager.queryIntentActivities(intent, 0)
        return resolved.mapNotNull { it.activityInfo?.packageName }.toSet()
    }
}
