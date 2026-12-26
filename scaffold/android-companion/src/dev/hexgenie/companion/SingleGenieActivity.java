package dev.hexgenie.companion;

import android.app.Activity;
import android.content.ComponentName;
import android.content.Context;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.graphics.Insets;
import android.os.Build;
import android.os.Bundle;
import android.os.Message;
import android.view.View;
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
import android.net.Uri;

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
import java.util.concurrent.TimeUnit;

/**
 * Locked-down Android WebView hosting PhoneGenie.local.html.
 * All WebView network loads stay blocked; PC Coordinator communication runs exclusively
 * through the typed GenieAndroid native bridge backed by CoordinatorBridge (Ed25519).
 */
public final class SingleGenieActivity extends Activity {
    private static final String ORIGIN = "https://companion.hexgenie.invalid/";
    private static final ExecutorService IO = Executors.newSingleThreadExecutor();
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

    private static String errJson(String msg) {
        return "{\"ok\":false,\"error\":" + CoordinatorBridge.jsonEscape(msg == null ? "error" : msg) + "}";
    }

    private String runSerial(CallableStr fn) {
        try {
            return IO.submit(fn::call).get(12, TimeUnit.SECONDS);
        } catch (Exception ex) {
            Throwable cause = ex.getCause() != null ? ex.getCause() : ex;
            return errJson(cause.getMessage());
        }
    }

    private interface CallableStr { String call() throws Exception; }

    /** Minimal typed bridge exposed to PhoneGenie.local.html. Zero raw URL or shell access. */
    public final class GenieJsBridge {
        @JavascriptInterface public String getConfig() {
            return "{\"ok\":true,\"paired\":" + bridge.isPaired()
                    + ",\"device_id\":" + CoordinatorBridge.jsonEscape(bridge.getDeviceId() == null ? "" : bridge.getDeviceId())
                    + ",\"hardware_tested\":false}";
        }
        @JavascriptInterface public String pair(String bundleJson) {
            return runSerial(() -> {
                JSONObject obj = new JSONObject(bundleJson);
                String url = obj.getString("base_url");
                String ch = obj.getString("challenge_id");
                String nonce = obj.getString("nonce");
                String secret = obj.getString("pairing_secret");
                return bridge.pair(url, ch, nonce, secret, null);
            });
        }
        @JavascriptInterface public String getState() {
            return runSerial(() -> bridge.isPaired()
                    ? bridge.getState()
                    : "{\"ok\":true,\"single_body\":true,\"active_task\":null,\"active_form\":\"breathe\",\"queue_depth\":0,\"stop_latched\":false,\"hardware_tested\":false}");
        }
        @JavascriptInterface public String sendCommand(String text, String idempotencyKey) {
            return runSerial(() -> bridge.sendCommand(text, idempotencyKey));
        }
        @JavascriptInterface public String approve(String taskId, String decision, long revision) {
            return runSerial(() -> {
                String resp = bridge.approve(taskId, decision, revision);
                // Persist verified terminal receipt from the top-level checkpoint object (never recent_receipts).
                JSONObject cp = new JSONObject(resp).optJSONObject("checkpoint");
                if (cp != null && !cp.isNull("result_digest")) {
                    String digest = cp.optString("result_digest", "");
                    String eff = cp.optString("effect_id", "");
                    long cpRev = cp.optLong("revision", revision + 1);
                    String cpJob = cp.optString("job_id", taskId);
                    if (digest.matches("[0-9a-f]{64}") && !eff.isEmpty()) {
                        try {
                            bridge.recordCheckpointReceipt(UUID.fromString(cpJob), UUID.fromString(eff), cpRev, digest);
                        } catch (IllegalArgumentException ignored) { /* non-UUID task id skipped */ }
                    }
                }
                return resp;
            });
        }
        @JavascriptInterface public String stop() {
            return runSerial(() -> bridge.stop());
        }
        @JavascriptInterface public String toggleHomeLauncher(boolean enabled) {
            ComponentName cn = new ComponentName(SingleGenieActivity.this, "dev.hexgenie.companion.GenieHomeLauncher");
            int state = enabled
                    ? PackageManager.COMPONENT_ENABLED_STATE_ENABLED
                    : PackageManager.COMPONENT_ENABLED_STATE_DISABLED;
            getPackageManager().setComponentEnabledSetting(cn, state, PackageManager.DONT_KILL_APP);
            return "{\"ok\":true,\"home_launcher_enabled\":" + enabled + "}";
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
                        && "data:text/html;charset=utf-8;base64,".equals(r.getUrl().toString())) {
                    return null;
                }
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
        if (web != null) {
            web.stopLoading();
            if (web.getParent() instanceof FrameLayout) ((FrameLayout) web.getParent()).removeView(web);
            web.destroy();
            web = null;
        }
        super.onDestroy();
    }
}
