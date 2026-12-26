package app.n00bgames.ssm;

import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.net.Uri;
import android.util.Base64;
import android.webkit.WebMessage;
import android.webkit.WebMessagePort;
import android.webkit.WebView;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * The page owns its cookies and blobs. It can offer a file but can't name a
 * destination or read a device file. Only Android's Save dialog supplies a URI.
 */
final class Downloads {
    private final MainActivity activity;
    private final WebView web;
    private final Uri origin;
    private final ExecutorService writer = Executors.newSingleThreadExecutor();
    private final String script;
    private WebMessagePort channel;
    private boolean choosing, saving;
    private OutputStream output; // used on writer only

    Downloads(MainActivity activity, WebView web, Site site) {
        this.activity = activity;
        this.web = web;
        this.origin = Uri.parse(site.origin);
        try (InputStream in = activity.getAssets().open("save.js")) {
            ByteArrayOutputStream bytes = new ByteArrayOutputStream();
            byte[] buffer = new byte[4096];
            int count;
            while ((count = in.read(buffer)) != -1) bytes.write(buffer,0,count);
            script = bytes.toString("UTF-8");
        } catch (IOException e) { throw new IllegalStateException(e); }
    }

    void connect() {
        if (channel != null) return;
        WebMessagePort[] pair = web.createWebMessageChannel();
        channel = pair[0];
        channel.setWebMessageCallback(new WebMessagePort.WebMessageCallback() {
            @Override public void onMessage(WebMessagePort port, WebMessage message) {
                if (port == channel && message.getData() != null) receive(message.getData());
            }
        });
        web.evaluateJavascript(script, ignored -> {
            if (channel == pair[0]) web.postWebMessage(new WebMessage("ssm-save", new WebMessagePort[]{pair[1]}),
                    origin);
            else pair[1].close();
        });
    }

    boolean busy() { return choosing || saving; }

    void fetch(String url) {
        if (channel == null) activity.notice(R.string.save_error);
        else channel.postMessage(new WebMessage("fetch:" + url));
    }

    private void receive(String data) {
        if ("busy".equals(data)) { activity.notice(R.string.busy); return; }
        if (data.startsWith("save:") && !saving && !choosing) {
            String name = data.substring(5).replaceAll("[^a-zA-Z0-9_. -]", "_");
            String type;
            if (name.endsWith(".json")) type = "application/json";
            else if (name.endsWith(".csv")) type = "text/csv";
            else if (name.endsWith(".sqlite3") || name.equals("install.sh") || name.equals("install.bat"))
                type = "application/octet-stream";
            else { fail(); return; }
            if (name.length() > 128) name = name.substring(name.length()-128);
            Intent save = new Intent(Intent.ACTION_CREATE_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE)
                    .setType(type).putExtra(Intent.EXTRA_TITLE,name);
            choosing = true;
            try { activity.startActivityForResult(save, MainActivity.SAVE); }
            catch (ActivityNotFoundException e) { choosing = false; fail(); }
        } else if (saving && data.startsWith("data:") && data.length() <= 100000) {
            WebMessagePort current = channel;
            writer.execute(() -> {
                try {
                    if (output == null) throw new IOException();
                    output.write(Base64.decode(data.substring(5), Base64.DEFAULT));
                    reply(current,"next");
                } catch (IOException | IllegalArgumentException e) { reply(current,"error"); }
            });
        } else if (saving && "done".equals(data)) {
            WebMessagePort current = channel;
            writer.execute(() -> reply(current, closeFile() ? "saved" : "error"));
        } else fail();
    }

    void destination(Uri uri) {
        if (!choosing || channel == null) return;
        choosing = false;
        if (uri == null || !"content".equals(uri.getScheme())) {
            channel.postMessage(new WebMessage("cancel"));
            return;
        }
        saving = true;
        WebMessagePort current = channel;
        writer.execute(() -> {
            try {
                output = activity.getContentResolver().openOutputStream(uri, "wt");
                reply(current, output == null ? "error" : "next");
            } catch (IOException | RuntimeException e) { reply(current,"error"); }
        });
    }

    private void reply(WebMessagePort current, String result) {
        activity.runOnUiThread(() -> {
            if (current != channel) return;
            if ("error".equals(result)) { fail(); return; }
            if ("saved".equals(result)) {
                saving = false;
                activity.notice(R.string.saved);
            }
            channel.postMessage(new WebMessage(result));
        });
    }

    private boolean closeFile() {
        if (output == null) return false;
        try { output.close(); return true; }
        catch (IOException e) { return false; }
        finally { output = null; }
    }

    private void fail() {
        saving = false;
        writer.execute(this::closeFile);
        channel.postMessage(new WebMessage("cancel"));
        activity.notice(R.string.save_error);
    }

    void reset() {
        if (channel != null) channel.close();
        channel = null;
        if (saving) activity.notice(R.string.save_error);
        saving = choosing = false;
        writer.execute(this::closeFile);
    }

    void close() { reset(); writer.shutdown(); }
}
