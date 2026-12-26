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
import java.util.concurrent.atomic.AtomicReference;

/**
 * Locked-down Android WebView hosting PhoneGenie.local.html.
 * All WebView network loads stay blocked; PC Coordinator communication runs asynchronously
 * through a minimal typed bridge backed by pinned-HTTPS CoordinatorBridge (Ed25519).
 * HOME alias mutation is intentionally NOT exposed to JavaScript.
 */
public final class SingleGenieActivity extends Activity {
    private static final String ORIGIN = "https://companion.hexgenie.invalid/";
    private final ExecutorService stopIo = Executors.newSingleThreadExecutor();
    private final ExecutorService cmdIo = Executors.newFixedThreadPool(2);
    private final ScheduledExecutorService timeoutSched = Executors.newSingleThreadScheduledExecutor();
    private final AtomicReference<Future<?>> activePoll = new AtomicReference<>(null);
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
        @Override public HandoffClient.Journal journalFor(UUID jobId) {
            return new AndroidJournal(SingleGenieActivity.this, jobId);
        }
    }

    private static String errJson(String status, String msg, int httpCode) {
        StringBuilder sb = new StringBuilder();
        sb.append("{\"ok\":false,\"status\":").append(CoordinatorBridge.jsonEscape(status));
        if (httpCode > 0) sb.append(",\"http_code\":").append(httpCode);
        sb.append(",\"error\":").append(CoordinatorBridge.jsonEscape(msg == null ? "error" : msg)).append('}');
        return sb.toString();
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

    private String executeOp(String op, String payloadJson) throws Exception {
        JSONObject obj = (payloadJson == null || payloadJson.trim().isEmpty()) ? new JSONObject() : new JSONObject(payloadJson);
        if ("unpair".equals(op)) {
            bridge.clearPairing();
            return "{\"ok\":true,\"status\":\"unpaired\",\"paired\":false}";
        }
        if ("pair".equals(op)) {
            return bridge.pair(
                    obj.getString("base_url"),
                    obj.getString("cert_sha256"),
                    obj.getString("challenge_id"),
                    obj.getString("nonce"),
                    obj.getString("pairing_secret"),
                    null);
        }
        if (!bridge.isPaired()) {
            return errJson("unpaired", "Not paired with PC Coordinator", 0);
        }
        switch (op) {
            case "getState": return bridge.getState();
            case "sendCommand": return bridge.sendCommand(obj.getString("text"), obj.getString("idempotency_key"));
            case "approve": {
                String eff = obj.has("effect_id") && !obj.isNull("effect_id") ? obj.optString("effect_id", "") : "";
                return bridge.approveAndRecord(obj.getString("task_id"), obj.getString("decision"), obj.getLong("revision"), eff);
            }
            case "resume": return bridge.resume();
            case "stop": return bridge.stop();
            default: return errJson("disconnected", "Unsupported bridge operation: " + op, 0);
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
            final boolean isStop = "stop".equals(op);
            final boolean isPoll = "getState".equals(op);
            if (isPoll) {
                Future<?> prev = activePoll.get();
                if (prev != null && !prev.isDone()) {
                    resolveJs(reqId, errJson("disconnected", "Poll already in flight", 0));
                    return;
                }
            }
            if (isStop) {
                Future<?> prev = activePoll.getAndSet(null);
                if (prev != null) prev.cancel(true);
            }
            ExecutorService exec = isStop ? stopIo : cmdIo;
            long timeoutS = isStop ? 8L : 10L;
            final AtomicReference<Boolean> completed = new AtomicReference<>(Boolean.FALSE);
            final Future<?> task = exec.submit(() -> {
                String out;
                try {
                    out = executeOp(op, payloadJson);
                } catch (CoordinatorBridge.HttpStatusException hex) {
                    String status = hex.statusCode == 403 ? "revoked" : "disconnected";
                    out = errJson(status, hex.getMessage(), hex.statusCode);
                } catch (IOException ioe) {
                    out = errJson("disconnected", ioe.getMessage(), 0);
                } catch (Exception ex) {
                    out = errJson(bridge.isPaired() ? "disconnected" : "unpaired", ex.getMessage(), 0);
                } finally {
                    if (isPoll) activePoll.set(null);
                }
                if (completed.compareAndSet(Boolean.FALSE, Boolean.TRUE)) resolveJs(reqId, out);
            });
            if (isPoll) activePoll.set(task);
            timeoutSched.schedule(() -> {
                if (completed.compareAndSet(Boolean.FALSE, Boolean.TRUE)) {
                    task.cancel(true);
                    if (isPoll) activePoll.set(null);
                    resolveJs(reqId, errJson("disconnected", "Request timed out", 0));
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
        sws.setAllowFileAccess(false);
        sws.setAllowContentAccess(false);
        sws.setBlockNetworkLoads(true);
        sw.setServiceWorkerClient(new ServiceWorkerClient() {
            @Override public WebResourceResponse shouldInterceptRequest(WebResourceRequest r) { return blocked(); }
        });

        FrameLayout holder = new FrameLayout(this);
        holder.setBackgroundColor(0xff090711);
        if (Build.VERSION.SDK_INT >= 30) {
            getWindow().setDecorFitsSystemWindows(false);
            holder.setOnApplyWindowInsetsListener((view, insets) -> {
                Insets safe = insets.getInsets(WindowInsets.Type.systemBars()
                        | WindowInsets.Type.displayCutout() | WindowInsets.Type.ime());
                view.setPadding(safe.left, safe.top, safe.right, safe.bottom);
                return WindowInsets.CONSUMED;
            });
        }

        web = new WebView(this);
        web.setNetworkAvailable(false);
        web.setBackgroundColor(0xff090711);
        web.setSaveEnabled(false);
        CookieManager.getInstance().setAcceptCookie(false);
        CookieManager.getInstance().setAcceptThirdPartyCookies(web, false);
        WebSettings s = web.getSettings();
        s.setAllowFileAccess(false);
        s.setAllowFileAccessFromFileURLs(false);
        s.setAllowUniversalAccessFromFileURLs(false);
        s.setAllowContentAccess(false);
        s.setGeolocationEnabled(false);
        s.setBlockNetworkLoads(true);
        s.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        s.setCacheMode(WebSettings.LOAD_NO_CACHE);
        s.setJavaScriptCanOpenWindowsAutomatically(false);
        s.setSupportMultipleWindows(true);
        s.setDomStorageEnabled(true);
        s.setJavaScriptEnabled(true);
        web.addJavascriptInterface(new GenieJsBridge(), "GenieAndroid");

        web.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) { return true; }
            @Override public boolean shouldOverrideUrlLoading(WebView v, String u) { return true; }
            @Override public WebResourceResponse shouldInterceptRequest(WebView v, WebResourceRequest r) {
                if (r.isForMainFrame() && "GET".equals(r.getMethod())
                        && "data:text/html;charset=utf-8;base64,".equals(r.getUrl().toString())) return null;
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

        holder.addView(web);
        setContentView(holder);
        web.loadDataWithBaseURL(ORIGIN, doc, "text/html", "UTF-8", ORIGIN);
    }

    @Override protected void onDestroy() {
        Future<?> prev = activePoll.getAndSet(null);
        if (prev != null) prev.cancel(true);
        stopIo.shutdownNow();
        cmdIo.shutdownNow();
        timeoutSched.shutdownNow();
        if (web != null) {
            web.stopLoading();
            if (web.getParent() instanceof FrameLayout) ((FrameLayout) web.getParent()).removeView(web);
            web.destroy();
            web = null;
        }
        super.onDestroy();
    }
}
