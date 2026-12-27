package dev.hexgenie.companion;

import android.app.Activity;
import android.content.Context;
import android.content.SharedPreferences;
import android.graphics.Insets;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Message;
import android.view.WindowInsets;
import android.webkit.CookieManager;
import android.webkit.GeolocationPermissions;
import android.webkit.JavascriptInterface;
import android.webkit.PermissionRequest;
import android.webkit.ServiceWorkerClient;
import android.webkit.ServiceWorkerController;
import android.webkit.ServiceWorkerWebSettings;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;

import org.hexgenie.hive.AndroidJournal;
import org.hexgenie.hive.HandoffClient;
import org.json.JSONObject;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.Collections;
import java.util.UUID;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicLong;
import java.util.concurrent.atomic.AtomicReference;

/**
 * Locked-down Android WebView hosting PhoneGenie.local.html.
 * Enforces session-generation fencing, atomic poll ownership, prioritized STOP cancellation,
 * mandatory effect_id receipt validation, and machine-readable error classification.
 */
public final class SingleGenieActivity extends Activity {
    private static final String ORIGIN = "https://companion.hexgenie.invalid/";
    private static final class PollSlot {
        final String reqId;
        final long gen;
        final AtomicBoolean settled = new AtomicBoolean(false);
        volatile Future<?> future;
        PollSlot(String reqId, long gen) { this.reqId = reqId; this.gen = gen; }
    }

    private static final class SessionSlot {
        final String reqId;
        final BridgeSessionGate.Ticket ticket;
        final AtomicBoolean settled = new AtomicBoolean(false);
        volatile Future<?> future;
        SessionSlot(String reqId, BridgeSessionGate.Ticket ticket) { this.reqId = reqId; this.ticket = ticket; }
    }

    private final ExecutorService stopIo = Executors.newSingleThreadExecutor();
    private final ExecutorService sessionIo = Executors.newSingleThreadExecutor();
    private final ExecutorService cmdIo = Executors.newFixedThreadPool(2);
    private final ScheduledExecutorService timeoutSched = Executors.newSingleThreadScheduledExecutor();
    private final AtomicReference<PollSlot> activePoll = new AtomicReference<>(null);
    private final AtomicReference<SessionSlot> activeSessionSlot = new AtomicReference<>(null);
    private final BridgeSessionGate gate = new BridgeSessionGate();
    private WebView web;
    private CoordinatorBridge bridge;

    private String loadAssetHtml() throws IOException {
        try (InputStream in = getAssets().open("PhoneGenie.local.html");
             ByteArrayOutputStream out = new ByteArrayOutputStream()) {
            byte[] buf = new byte[16384];
            int n;
            while ((n = in.read(buf)) != -1) out.write(buf, 0, n);
            return new String(out.toByteArray(), StandardCharsets.UTF_8);
        }
    }

    private static WebResourceResponse blocked() {
        return new WebResourceResponse("text/plain", "UTF-8", 403, "Blocked",
                Collections.singletonMap("Cache-Control", "no-store"),
                new ByteArrayInputStream(new byte[0]));
    }

    private final class PrefKeyStore implements CoordinatorBridge.KeyStore {
        private final SharedPreferences prefs = getSharedPreferences("hexgenie_companion", Context.MODE_PRIVATE);
        @Override public String load(String key) { return prefs.getString(key, null); }
        @Override public void save(String key, String value) { prefs.edit().putString(key, value).apply(); }
        @Override public HandoffClient.Journal journalFor(UUID jobId) { return new AndroidJournal(SingleGenieActivity.this, jobId); }
    }

    private static String errJson(String status, String errorCode, String msg, int httpCode) {
        StringBuilder sb = new StringBuilder();
        sb.append("{\"ok\":false,\"status\":").append(CoordinatorBridge.jsonEscape(status));
        if (errorCode != null && !errorCode.isEmpty()) sb.append(",\"error_code\":").append(CoordinatorBridge.jsonEscape(errorCode));
        if (httpCode > 0) sb.append(",\"http_code\":").append(httpCode);
        sb.append(",\"error\":").append(CoordinatorBridge.jsonEscape(msg == null ? "error" : msg)).append('}');
        return sb.toString();
    }

    private String classifyHttpError(CoordinatorBridge.HttpStatusException hex) {
        String ec = hex.errorCode();
        if ("device_revoked".equals(ec)) return "revoked";
        if ("pairing_expired".equals(ec) || "pairing_invalid".equals(ec)) return bridge.isPaired() ? "forbidden" : "unpaired";
        if (hex.statusCode == 401) return "auth_error";
        if (hex.statusCode == 403) return "forbidden";
        if (hex.statusCode >= 400 && hex.statusCode < 500) return bridge.isPaired() ? "paired" : "unpaired";
        return "disconnected";
    }

    private void resolveJs(final String reqId, final String jsonResult) {
        runOnUiThread(() -> {
            if (web == null) return;
            String js = "window.__genieBridgeResolve && window.__genieBridgeResolve("
                    + CoordinatorBridge.jsonEscape(reqId) + ","
                    + CoordinatorBridge.jsonEscape(jsonResult) + ")";
            web.evaluateJavascript(js, null);
        });
    }

    private void cancelActivePoll(String status, String errorCode, String msg) {
        PollSlot prev = activePoll.getAndSet(null);
        if (prev != null) {
            if (prev.future != null) prev.future.cancel(true);
            if (prev.settled.compareAndSet(false, true)) resolveJs(prev.reqId, errJson(status, errorCode, msg, 0));
        }
    }

    private String executeOp(String op, String payloadJson, final BridgeSessionGate.Ticket ticket) throws Exception {
        JSONObject obj = (payloadJson == null || payloadJson.trim().isEmpty()) ? new JSONObject() : new JSONObject(payloadJson);
        if ("unpair".equals(op)) {
            if (!ticket.isCurrent()) throw new CoordinatorBridge.SupersededException("Superseded unpair");
            cancelActivePoll("superseded", "session_changed", "Unpaired while poll was in flight");
            bridge.clearPairingWithFence(ticket);
            return "{\"ok\":true,\"status\":\"unpaired\",\"paired\":false}";
        }
        if ("pair".equals(op)) {
            String resp = bridge.pairWithFence(obj.getString("base_url"), obj.getString("cert_sha256"),
                    obj.getString("challenge_id"), obj.getString("nonce"), obj.getString("pairing_secret"), null, ticket);
            cancelActivePoll("superseded", "session_changed", "Paired new session");
            return resp;
        }
        if (!ticket.isCurrent()) throw new CoordinatorBridge.SupersededException("Session changed before execution");
        if (!bridge.isPaired()) return errJson("unpaired", "unpaired", "Not paired with PC Coordinator", 0);
        switch (op) {
            case "getState": return bridge.getState(ticket);
            case "sendCommand": return bridge.sendCommand(obj.getString("text"), obj.getString("idempotency_key"), ticket);
            case "approve": {
                String eff = obj.getString("effect_id");
                if (eff == null || eff.trim().isEmpty()) throw new SecurityException("Missing required effect_id");
                return bridge.approveAndRecord(obj.getString("task_id"), obj.getString("decision"), obj.getLong("revision"), eff.trim(), ticket);
            }
            case "resume": return bridge.resume(ticket);
            case "stop": return bridge.stop(ticket);
            default: return errJson("disconnected", "unsupported_op", "Unsupported bridge operation: " + op, 0);
        }
    }

    /** Minimal typed async bridge exposed to PhoneGenie.local.html. Zero raw URL or component mutation. */
    public final class GenieJsBridge {
        @JavascriptInterface public String getConfig() {
            return "{\"ok\":true,\"paired\":" + bridge.isPaired()
                    + ",\"device_id\":" + CoordinatorBridge.jsonEscape(bridge.getDeviceId() == null ? "" : bridge.getDeviceId())
                    + ",\"base_url\":" + CoordinatorBridge.jsonEscape(bridge.getBaseUrl() == null ? "" : bridge.getBaseUrl())
                    + ",\"hardware_tested\":false}";
        }

        @JavascriptInterface public void callAsync(final String reqId, final String op, final String payloadJson) {
            if (reqId == null || reqId.isEmpty() || op == null) return;
            final BridgeSessionGate.Ticket ticket;
            try { ticket = gate.admit(op, payloadJson); }
            catch (CoordinatorBridge.SupersededException sex) {
                resolveJs(reqId, errJson("superseded", "session_changed", sex.getMessage(), 0));
                return;
            }
            final boolean isStop = ticket.isStop;
            final boolean isPoll = "getState".equals(op);
            final boolean isSessionMut = ticket.isSessionMut;
            final PollSlot slot = isPoll ? new PollSlot(reqId, ticket.reqGen) : null;
            final SessionSlot sessSlot = isSessionMut ? new SessionSlot(reqId, ticket) : null;
            if (isSessionMut) {
                cancelActivePoll("superseded", "session_changed", "Session mutation started");
                SessionSlot prevSess = activeSessionSlot.getAndSet(sessSlot);
                if (prevSess != null) {
                    prevSess.ticket.finish();
                    if (prevSess.future != null) prevSess.future.cancel(true);
                    if (prevSess.settled.compareAndSet(false, true)) {
                        resolveJs(prevSess.reqId, errJson("superseded", "session_changed", "Superseded by newer session mutation", 0));
                    }
                }
            }
            if (isPoll) {
                if (!activePoll.compareAndSet(null, slot)) {
                    ticket.finish();
                    resolveJs(reqId, errJson("disconnected", "poll_in_flight", "Poll already in flight", 0));
                    return;
                }
            }
            if (isStop) cancelActivePoll("cancelled", "poll_cancelled", "Cancelled by STOP");
            ExecutorService exec = isStop ? stopIo : (isSessionMut ? sessionIo : cmdIo);
            long timeoutS = isStop ? 8L : 10L;
            final AtomicBoolean settled = isPoll ? slot.settled : (isSessionMut ? sessSlot.settled : new AtomicBoolean(false));
            final Future<?> task;
            try {
                task = exec.submit(() -> {
                    String out;
                    try {
                        if (!ticket.isCurrent()) {
                            out = errJson("superseded", "session_changed", "Session or STOP changed before request started", 0);
                        } else {
                            out = executeOp(op, payloadJson, ticket);
                            if (!ticket.isCurrent()) {
                                out = errJson("superseded", "session_changed", "Session or STOP changed while request was in flight", 0);
                            }
                        }
                    } catch (CoordinatorBridge.SupersededException sex) {
                        out = errJson("superseded", "session_changed", sex.getMessage(), 0);
                    } catch (CoordinatorBridge.HttpStatusException hex) {
                        out = errJson(classifyHttpError(hex), hex.errorCode(), hex.getMessage(), hex.statusCode);
                    } catch (IOException ioe) {
                        out = errJson("disconnected", "network_error", ioe.getMessage(), 0);
                    } catch (Exception ex) {
                        out = errJson(bridge.isPaired() ? "forbidden" : "unpaired", "bridge_error", ex.getMessage(), 0);
                    } finally {
                        ticket.finish();
                        if (isSessionMut) activeSessionSlot.compareAndSet(sessSlot, null);
                        if (isPoll) activePoll.compareAndSet(slot, null);
                    }
                    if (settled.compareAndSet(false, true)) resolveJs(reqId, out);
                });
            } catch (RuntimeException rex) {
                ticket.finish();
                if (isSessionMut) activeSessionSlot.compareAndSet(sessSlot, null);
                if (isPoll) activePoll.compareAndSet(slot, null);
                resolveJs(reqId, errJson("disconnected", "executor_rejected", rex.getMessage(), 0));
                return;
            }
            if (isSessionMut) sessSlot.future = task;
            if (isPoll) slot.future = task;
            timeoutSched.schedule(() -> {
                if (settled.compareAndSet(false, true)) {
                    ticket.invalidateOnTimeout();
                    task.cancel(true);
                    if (isSessionMut) activeSessionSlot.compareAndSet(sessSlot, null);
                    if (isPoll) activePoll.compareAndSet(slot, null);
                    resolveJs(reqId, errJson("disconnected", "timeout", "Request timed out", 0));
                }
            }, timeoutS, TimeUnit.SECONDS);
        }
    }

    @Override @SuppressWarnings("deprecation")
    protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        final String doc;
        try { doc = loadAssetHtml(); } catch (IOException ex) { finish(); return; }
        bridge = new CoordinatorBridge(new PrefKeyStore());
        WebView.setWebContentsDebuggingEnabled(false);

        ServiceWorkerController sw = ServiceWorkerController.getInstance();
        ServiceWorkerWebSettings sws = sw.getServiceWorkerWebSettings();
        sws.setAllowFileAccess(false); sws.setAllowContentAccess(false); sws.setBlockNetworkLoads(true);
        sw.setServiceWorkerClient(new ServiceWorkerClient() { @Override public WebResourceResponse shouldInterceptRequest(WebResourceRequest r) { return blocked(); } });

        FrameLayout holder = new FrameLayout(this);
        holder.setBackgroundColor(0xff090711);
        if (Build.VERSION.SDK_INT >= 30) {
            getWindow().setDecorFitsSystemWindows(false);
            holder.setOnApplyWindowInsetsListener((view, insets) -> {
                Insets safe = insets.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout() | WindowInsets.Type.ime());
                view.setPadding(safe.left, safe.top, safe.right, safe.bottom);
                return WindowInsets.CONSUMED;
            });
        }

        web = new WebView(this);
        web.setNetworkAvailable(false); web.setBackgroundColor(0xff090711); web.setSaveEnabled(false);
        CookieManager.getInstance().setAcceptCookie(false);
        CookieManager.getInstance().setAcceptThirdPartyCookies(web, false);
        WebSettings s = web.getSettings();
        s.setAllowFileAccess(false); s.setAllowFileAccessFromFileURLs(false); s.setAllowUniversalAccessFromFileURLs(false);
        s.setAllowContentAccess(false); s.setGeolocationEnabled(false); s.setBlockNetworkLoads(true);
        s.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW); s.setCacheMode(WebSettings.LOAD_NO_CACHE);
        s.setJavaScriptCanOpenWindowsAutomatically(false); s.setSupportMultipleWindows(true);
        s.setDomStorageEnabled(true); s.setJavaScriptEnabled(true);
        web.addJavascriptInterface(new GenieJsBridge(), "GenieAndroid");
        web.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) { return true; }
            @Override public boolean shouldOverrideUrlLoading(WebView v, String u) { return true; }
            @Override public WebResourceResponse shouldInterceptRequest(WebView v, WebResourceRequest r) {
                if (r.isForMainFrame() && "GET".equals(r.getMethod()) && "data:text/html;charset=utf-8;base64,".equals(r.getUrl().toString())) return null;
                return blocked();
            }
            @Override public WebResourceResponse shouldInterceptRequest(WebView v, String u) { return blocked(); }
        });
        web.setWebChromeClient(new WebChromeClient() {
            @Override public void onPermissionRequest(PermissionRequest r) { r.deny(); }
            @Override public void onGeolocationPermissionsShowPrompt(String o, GeolocationPermissions.Callback cb) { cb.invoke(o, false, false); }
            @Override public boolean onCreateWindow(WebView v, boolean d, boolean g, Message m) { return false; }
            @Override public boolean onShowFileChooser(WebView v, ValueCallback<Uri[]> cb, FileChooserParams p) { cb.onReceiveValue(null); return true; }
        });
        holder.addView(web); setContentView(holder);
        web.loadDataWithBaseURL(ORIGIN, doc, "text/html", "UTF-8", ORIGIN);
    }

    @Override protected void onDestroy() {
        gate.destroy();
        cancelActivePoll("cancelled", "destroyed", "Activity destroyed");
        stopIo.shutdownNow(); sessionIo.shutdownNow(); cmdIo.shutdownNow(); timeoutSched.shutdownNow();
        if (web != null) {
            web.stopLoading();
            if (web.getParent() instanceof FrameLayout) ((FrameLayout) web.getParent()).removeView(web);
            web.destroy(); web = null;
        }
        super.onDestroy();
    }
}
