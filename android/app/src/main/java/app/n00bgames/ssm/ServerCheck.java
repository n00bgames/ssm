package app.n00bgames.ssm;

import android.content.Context;

import org.json.JSONException;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.SocketTimeoutException;
import java.net.URL;
import java.nio.charset.StandardCharsets;

import javax.net.ssl.HttpsURLConnection;
import javax.net.ssl.SSLException;

/** Probe the public SSM endpoints without the WebView cookie store or redirects. */
final class ServerCheck {
    private static JSONObject read(Site site, String path) throws IOException, JSONException {
        HttpsURLConnection connection = (HttpsURLConnection) new URL(site.origin + path).openConnection();
        try {
            connection.setInstanceFollowRedirects(false);
            connection.setConnectTimeout(5000);
            connection.setReadTimeout(5000);
            connection.setUseCaches(false);
            connection.setRequestProperty("Accept", "application/json");
            if (connection.getResponseCode() != 200) throw new JSONException("Unavailable endpoint");
            try (InputStream in = connection.getInputStream()) {
                ByteArrayOutputStream bytes = new ByteArrayOutputStream();
                byte[] buffer = new byte[1024];
                int count;
                while ((count = in.read(buffer)) != -1) {
                    if (bytes.size() + count > 8192) throw new JSONException("Oversized response");
                    bytes.write(buffer, 0, count);
                }
                return new JSONObject(bytes.toString(StandardCharsets.UTF_8.name()));
            }
        } finally {
            connection.disconnect();
        }
    }

    static String version(Site site) throws IOException, JSONException {
        JSONObject health = read(site, "/health");
        if (!"ok".equals(health.getString("status"))) throw new JSONException("Unhealthy");
        JSONObject version = read(site, "/api/version");
        String current = version.getString("current");
        if (!current.matches("v?[0-9]+[.][0-9]+[.][0-9]+") ||
                !"https://github.com/n00bgames/ssm".equals(version.getString("repository"))) {
            throw new JSONException("Unexpected server");
        }
        return current;
    }

    static String error(Context context, Exception e) {
        if (e instanceof SSLException) return context.getString(R.string.tls_error);
        if (e instanceof SocketTimeoutException) return context.getString(R.string.timeout_error);
        if (e instanceof JSONException) return context.getString(R.string.not_ssm);
        return context.getString(R.string.connection_error);
    }
}
