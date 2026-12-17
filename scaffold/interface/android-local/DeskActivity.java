package dev.hexgenie.offlineproof;

import android.app.Activity;
import android.graphics.Insets;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Message;
import android.view.View;
import android.view.WindowInsets;
import android.webkit.*;
import android.widget.FrameLayout;
import android.widget.Toast;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.Collections;

/** Test-only local desk. The caller cannot supply a URL, content or file. */
public final class DeskActivity extends Activity {
    private static final String ORIGIN = "https://hexgenie.invalid/";
    private WebView desk;

    private String html() throws IOException {
        try (InputStream in = getAssets().open("HexGenieOS.html");
             ByteArrayOutputStream out = new ByteArrayOutputStream()) {
            byte[] buffer = new byte[16384];
            int n;
            while ((n = in.read(buffer)) != -1) out.write(buffer, 0, n);
            return new String(out.toByteArray(), StandardCharsets.UTF_8);
        }
    }

    private static WebResourceResponse blocked() {
        return new WebResourceResponse("text/plain", "UTF-8", 403, "Blocked",
                Collections.singletonMap("Cache-Control", "no-store"),
                new ByteArrayInputStream(new byte[0]));
    }

    private static void blockWorkers() {
        ServiceWorkerController controller = ServiceWorkerController.getInstance();
        ServiceWorkerWebSettings settings = controller.getServiceWorkerWebSettings();
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setBlockNetworkLoads(true);
        controller.setServiceWorkerClient(new ServiceWorkerClient() {
            @Override public WebResourceResponse shouldInterceptRequest(WebResourceRequest request) {
                return blocked();
            }
        });
    }

    private void localOnly() {
        Toast.makeText(this, "File import and export are disabled in this test build.",
                Toast.LENGTH_SHORT).show();
    }

    @Override @SuppressWarnings("deprecation")
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        final String document;
        try {
            document = html();
        } catch (IOException ex) {
            finish();
            return;
        }

        WebView.setWebContentsDebuggingEnabled(false);
        blockWorkers();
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
        desk = new WebView(this);
        desk.setNetworkAvailable(false);
        desk.setBackgroundColor(0xff090711);
        desk.setSaveEnabled(false);
        desk.setImportantForAutofill(View.IMPORTANT_FOR_AUTOFILL_NO_EXCLUDE_DESCENDANTS);
        if (Build.VERSION.SDK_INT >= 29) {
            desk.setImportantForContentCapture(View.IMPORTANT_FOR_CONTENT_CAPTURE_NO_EXCLUDE_DESCENDANTS);
        }
        CookieManager.getInstance().setAcceptCookie(false);
        CookieManager.getInstance().setAcceptThirdPartyCookies(desk, false);
        WebSettings prefs = desk.getSettings();
        prefs.setAllowFileAccess(false);
        prefs.setAllowFileAccessFromFileURLs(false);
        prefs.setAllowUniversalAccessFromFileURLs(false);
        prefs.setAllowContentAccess(false);
        prefs.setGeolocationEnabled(false);
        prefs.setSaveFormData(false);
        prefs.setBlockNetworkLoads(true);
        prefs.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        prefs.setCacheMode(WebSettings.LOAD_NO_CACHE);
        prefs.setDisabledActionModeMenuItems(WebSettings.MENU_ITEM_SHARE
                | WebSettings.MENU_ITEM_WEB_SEARCH | WebSettings.MENU_ITEM_PROCESS_TEXT);
        prefs.setJavaScriptCanOpenWindowsAutomatically(false);
        prefs.setSupportMultipleWindows(true); // Send popups to our denying onCreateWindow.
        prefs.setDomStorageEnabled(true);       // Desk preferences and explicit local saves.
        prefs.setJavaScriptEnabled(true);       // Only the signed inline application.

        desk.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                return true;
            }
            @Override public boolean shouldOverrideUrlLoading(WebView view, String url) {
                return true;
            }
            @Override public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
                // Chromium represents loadDataWithBaseURL's in-memory document by
                // this empty placeholder. Only this frame can fall through to it.
                if (request.isForMainFrame() && "GET".equals(request.getMethod())
                        && "data:text/html;charset=utf-8;base64,".equals(request.getUrl().toString())) {
                    return null;
                }
                return blocked();
            }
            @Override public WebResourceResponse shouldInterceptRequest(WebView view, String url) {
                return blocked();
            }
        });
        desk.setWebChromeClient(new WebChromeClient() {
            @Override public void onPermissionRequest(PermissionRequest request) {
                request.deny();
            }
            @Override public void onGeolocationPermissionsShowPrompt(String origin,
                    GeolocationPermissions.Callback callback) {
                callback.invoke(origin, false, false);
            }
            @Override public boolean onCreateWindow(WebView view, boolean dialog,
                    boolean gesture, Message result) {
                return false;
            }
            @Override public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> callback,
                    FileChooserParams params) {
                callback.onReceiveValue(null);
                localOnly();
                return true;
            }
        });
        desk.setDownloadListener((url, ua, disposition, mime, length) -> localOnly());
        holder.addView(desk);
        setContentView(holder);
        // Use a reserved HTTPS origin for app-local storage, without a URL request.
        desk.loadDataWithBaseURL(ORIGIN, document, "text/html", "UTF-8", ORIGIN);
    }

    @Override protected void onPause() {
        if (desk != null) desk.onPause();
        super.onPause();
    }

    @Override protected void onResume() {
        super.onResume();
        if (desk != null) desk.onResume();
    }

    @Override protected void onDestroy() {
        if (desk != null) {
            desk.stopLoading();
            if (desk.getParent() instanceof FrameLayout) {
                ((FrameLayout) desk.getParent()).removeView(desk);
            }
            desk.destroy();
            desk = null;
        }
        super.onDestroy();
    }
}
