package app.n00bgames.ssm;

import android.annotation.SuppressLint;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.SharedPreferences;
import android.content.ActivityNotFoundException;
import android.content.ClipData;
import android.content.Intent;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.text.TextUtils;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowInsets;
import android.webkit.CookieManager;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.TextView;
import android.widget.Toast;

import androidx.webkit.WebViewCompat;
import androidx.webkit.WebViewFeature;

import java.util.LinkedHashSet;
import java.util.Set;

public final class MainActivity extends Activity {
    static final int PICK = 101, SAVE = 102;
    private final Site defaultSite = new Site(BuildConfig.SITE);
    private Site site;
    private CookieManager cookies;
    private AlertDialog serverDialog;
    private WebView web;
    private ProgressBar progress;
    private LinearLayout offline;
    private ValueCallback<Uri[]> upload;
    private boolean multiple;
    private Downloads downloads;
    private String retry;
    private boolean loadFailed;

    @Override
    @SuppressLint("SetJavaScriptEnabled")
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        SharedPreferences prefs = getSharedPreferences("server", MODE_PRIVATE);
        web = new WebView(this);
        try {
            site = new Site(prefs.getString("origin", defaultSite.origin));
            if (!site.origin.equals(defaultSite.origin)) {
                if (WebViewFeature.isFeatureSupported(WebViewFeature.MULTI_PROFILE)) {
                    WebViewCompat.setProfile(web, site.profileName());
                    cookies = WebViewCompat.getProfile(web).getCookieManager();
                } else throw new UnsupportedOperationException();
            }
        } catch (IllegalArgumentException | UnsupportedOperationException | IllegalStateException e) {
            // Never open a custom server in the original installation's profile.
            web.destroy();
            web = new WebView(this);
            site = defaultSite;
            prefs.edit().remove("origin").apply();
            notice(R.string.profiles_required);
        }
        if (cookies == null) cookies = CookieManager.getInstance();
        retry = site.origin + "/";
        LinearLayout screen = new LinearLayout(this);
        screen.setOrientation(LinearLayout.VERTICAL);
        Button server = new Button(this, null, android.R.attr.borderlessButtonStyle);
        server.setAllCaps(false);
        server.setSingleLine();
        server.setEllipsize(TextUtils.TruncateAt.MIDDLE);
        server.setText(site.authority);
        server.setContentDescription(getString(R.string.server_bar, site.authority));
        server.setGravity(Gravity.CENTER_VERTICAL | Gravity.START);
        server.setPadding(dp(16), 0, dp(16), 0);
        server.setCompoundDrawablePadding(dp(12));
        server.setCompoundDrawablesRelativeWithIntrinsicBounds(0, 0, R.drawable.ic_settings, 0);
        server.setOnClickListener(v -> {
            if (downloads.busy()) { notice(R.string.busy); return; }
            boolean profiles = WebViewFeature.isFeatureSupported(WebViewFeature.MULTI_PROFILE);
            serverDialog = ServerSettings.show(this, site, defaultSite, profiles, selected -> {
                if (downloads.busy()) { notice(R.string.busy); return; }
                SharedPreferences.Editor edit = prefs.edit();
                if (selected.origin.equals(defaultSite.origin)) edit.remove("origin");
                else edit.putString("origin", selected.origin);
                edit.apply();
                serverDialog.dismiss();
                recreate();
            });
        });
        screen.addView(server, ViewGroup.LayoutParams.MATCH_PARENT, dp(48));
        FrameLayout root = new FrameLayout(this);
        root.setBackgroundColor(getColor(R.color.background));
        if (Build.VERSION.SDK_INT >= 35) {
            screen.setOnApplyWindowInsetsListener((view, insets) -> {
                var padding = insets.getInsets(WindowInsets.Type.systemBars() |
                        WindowInsets.Type.displayCutout() | WindowInsets.Type.ime());
                view.setPadding(padding.left, padding.top, padding.right, padding.bottom);
                return WindowInsets.CONSUMED;
            });
        }
        web.setBackgroundColor(getColor(R.color.background));
        web.setImportantForAutofill(View.IMPORTANT_FOR_AUTOFILL_YES);
        root.addView(web);
        progress = new ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal);
        root.addView(progress, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(3)));
        offline = new LinearLayout(this);
        offline.setBackgroundColor(getColor(R.color.background));
        offline.setOrientation(LinearLayout.VERTICAL);
        offline.setGravity(Gravity.CENTER);
        offline.setVisibility(View.GONE);
        ImageView logo = new ImageView(this);
        logo.setImageResource(R.drawable.ssm_mark);
        offline.addView(logo, dp(140), dp(140));
        TextView title = new TextView(this);
        title.setText(R.string.unavailable);
        title.setTextSize(22);
        offline.addView(title);
        TextView hint = new TextView(this);
        hint.setText(R.string.offline);
        hint.setPadding(dp(16),dp(8),dp(16),dp(20));
        offline.addView(hint);
        Button reload = new Button(this);
        reload.setText(R.string.retry);
        reload.setTextColor(getColor(R.color.background));
        reload.setBackgroundTintList(getColorStateList(R.color.accent));
        reload.setOnClickListener(v -> {
            reload.setEnabled(false);
            web.loadUrl(retry);
        });
        offline.addView(reload);
        root.addView(offline);
        screen.addView(root, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1));
        setContentView(screen);

        WebSettings settings = web.getSettings();
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setBuiltInZoomControls(true);
        settings.setDisplayZoomControls(false);
        cookies.setAcceptThirdPartyCookies(web, false);
        downloads = new Downloads(this, web, site);
        web.setDownloadListener((url, agent, disposition, type, length) -> {
            if (site.contains(web.getUrl()) && site.export(url)) downloads.fetch(url);
            else notice(R.string.save_error);
        });
        web.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                Uri uri = request.getUrl();
                if (request.isForMainFrame() && site.contains(view.getUrl()) && site.export(uri.toString())) {
                    downloads.fetch(uri.toString());
                    return true;
                }
                if (site.contains(uri.toString())) return false;
                if (request.isForMainFrame() && ("https".equalsIgnoreCase(uri.getScheme()) ||
                        "http".equalsIgnoreCase(uri.getScheme())) && uri.getHost() != null) {
                    try {
                        startActivity(new Intent(Intent.ACTION_VIEW, uri).addCategory(Intent.CATEGORY_BROWSABLE));
                    } catch (ActivityNotFoundException noBrowser) { notice(R.string.browser_error); }
                }
                return true;
            }

            @Override public void onPageStarted(WebView view, String url, android.graphics.Bitmap icon) {
                downloads.reset();
                finishUpload(null);
                if (!site.contains(url)) {
                    view.stopLoading();
                    showError();
                    return;
                }
                loadFailed = false;
                retry = url;
                web.setVisibility(View.VISIBLE);
            }

            @Override public void onPageCommitVisible(WebView view, String url) {
                // Keep the retry panel over WebView's old network error until new pixels are ready.
                if (!loadFailed && site.contains(url)) offline.setVisibility(View.GONE);
            }

            @Override public void onPageFinished(WebView view, String url) {
                reload.setEnabled(true);
                if (!loadFailed && site.contains(url) && site.contains(view.getUrl())) {
                    offline.setVisibility(View.GONE);
                    downloads.connect();
                }
                cookies.flush();
            }

            @Override public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
                if (request.isForMainFrame()) showError();
            }

            @Override public void onReceivedHttpError(WebView view, WebResourceRequest request, WebResourceResponse error) {
                if (request.isForMainFrame() && error.getStatusCode() >= 500) showError();
            }
        });
        web.setWebChromeClient(new WebChromeClient() {
            @Override public void onProgressChanged(WebView view, int value) {
                progress.setProgress(value);
                progress.setVisibility(value < 100 && offline.getVisibility() != View.VISIBLE ? View.VISIBLE : View.GONE);
            }

            @Override public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> callback,
                                                       FileChooserParams params) {
                if (upload != null || !site.contains(view.getUrl())) return false;
                multiple = params.getMode() == FileChooserParams.MODE_OPEN_MULTIPLE;
                Intent intent = new Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE)
                        .setType("*/*").putExtra(Intent.EXTRA_ALLOW_MULTIPLE, multiple);
                Set<String> types = new LinkedHashSet<>();
                for (String value : params.getAcceptTypes()) {
                    for (String item : value.split(",")) {
                        String mime = item.trim();
                        if (mime.equals(".json")) mime = "application/json";
                        if (mime.equals(".zip")) mime = "application/zip";
                        if (mime.contains("/")) types.add(mime);
                    }
                }
                if (types.contains("application/zip")) types.add("application/x-zip-compressed");
                if (!types.isEmpty()) intent.putExtra(Intent.EXTRA_MIME_TYPES, types.toArray(new String[0]));
                upload = callback;
                try { startActivityForResult(intent, PICK); }
                catch (ActivityNotFoundException missing) {
                    finishUpload(null);
                    notice(R.string.chooser_error);
                }
                return true;
            }
        });
        if (Build.VERSION.SDK_INT >= 33) {
            getOnBackInvokedDispatcher().registerOnBackInvokedCallback(
                    android.window.OnBackInvokedDispatcher.PRIORITY_DEFAULT, this::navigateBack);
        }
        web.loadUrl(retry);
    }

    private void showError() {
        loadFailed = true;
        web.setVisibility(View.GONE);
        progress.setVisibility(View.GONE);
        offline.setVisibility(View.VISIBLE);
    }

    private int dp(int value) { return Math.round(value * getResources().getDisplayMetrics().density); }
    void notice(int text) { Toast.makeText(this, text, Toast.LENGTH_SHORT).show(); }

    private void finishUpload(Uri[] files) {
        ValueCallback<Uri[]> callback = upload;
        upload = null;
        if (callback != null) callback.onReceiveValue(files);
    }

    @Override protected void onActivityResult(int code, int result, Intent data) {
        super.onActivityResult(code, result, data);
        if (result != RESULT_OK) data = null;
        if (code == SAVE) {
            downloads.destination(data == null ? null : data.getData());
        } else if (code == PICK) {
            Set<Uri> files = new LinkedHashSet<>();
            if (data != null && site.contains(web.getUrl())) {
                ClipData clip = data.getClipData();
                if (clip != null) {
                    for (int i = 0; i < clip.getItemCount() && (multiple || i == 0); i++)
                        files.add(clip.getItemAt(i).getUri());
                } else files.add(data.getData());
            }
            files.removeIf(uri -> uri == null || !"content".equals(uri.getScheme()));
            finishUpload(files.isEmpty() ? null : files.toArray(new Uri[0]));
        }
    }

    @Override public void onBackPressed() { navigateBack(); }

    private void navigateBack() {
        if (offline.getVisibility() == View.VISIBLE) {
            if (web.canGoBack()) web.goBack(); else finish();
            return;
        }
        web.evaluateJavascript("(()=>{if(document.querySelector('#register:not([hidden])')){"
                + "document.querySelector('#back').click();return true;}"
                + "const d=document.querySelector('dialog[open]');if(!d)return false;"
                + "if(d.dispatchEvent(new Event('cancel',{cancelable:true})))d.close();return true})()", handled -> {
            if (isFinishing() || isDestroyed() || "true".equals(handled)) return;
            if (web.canGoBack()) web.goBack(); else moveTaskToBack(true);
        });
    }

    @Override protected void onPause() {
        web.onPause();
        cookies.flush();
        super.onPause();
    }

    @Override protected void onResume() {
        super.onResume();
        web.onResume();
    }

    @Override protected void onDestroy() {
        if (serverDialog != null) serverDialog.dismiss();
        finishUpload(null);
        downloads.close();
        ((ViewGroup)web.getParent()).removeView(web);
        web.destroy();
        super.onDestroy();
    }
}
