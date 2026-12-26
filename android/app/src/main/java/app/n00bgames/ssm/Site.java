package app.n00bgames.ssm;

import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.util.Locale;
import java.util.UUID;

/** Only the configured HTTPS origin can navigate inside the app. */
final class Site {
    final String origin;
    final String authority;

    Site(String input) {
        URI uri = URI.create(input.trim());
        if (!("".equals(uri.getRawPath()) || "/".equals(uri.getRawPath())) ||
                uri.getRawQuery() != null || uri.getRawFragment() != null) {
            throw new IllegalArgumentException();
        }
        authority = authority(uri);
        origin = "https://" + authority;
    }

    private static String authority(URI uri) {
        String host = uri.getHost();
        int port = uri.getPort();
        if (!"https".equalsIgnoreCase(uri.getScheme()) || host == null || host.isEmpty() ||
                host.contains("%") || host.endsWith(".") || host.length() > 253 ||
                uri.getRawUserInfo() != null || port == 0 || port > 65535 ||
                !(host + (port == -1 ? "" : ":" + port)).equalsIgnoreCase(uri.getRawAuthority())) {
            throw new IllegalArgumentException();
        }
        // Avoid numeric host aliases that WebView could interpret as a different IP.
        String last = host.substring(host.lastIndexOf('.') + 1);
        if (last.matches("(?i)0x[0-9a-f]*")) throw new IllegalArgumentException();
        if (last.matches("[0-9]+")) {
            String[] octets = host.split("[.]");
            if (octets.length != 4) throw new IllegalArgumentException();
            for (String part : octets) {
                if (!part.matches("0|[1-9][0-9]{0,2}") || Integer.parseInt(part) > 255)
                    throw new IllegalArgumentException();
            }
        }
        return host.toLowerCase(Locale.ROOT) + (port == -1 || port == 443 ? "" : ":" + port);
    }

    String profileName() {
        return "ssm-" + UUID.nameUUIDFromBytes(origin.getBytes(StandardCharsets.UTF_8));
    }

    boolean contains(String url) {
        if (url == null) return false;
        try {
            return authority.equals(authority(URI.create(url)));
        } catch (IllegalArgumentException malformed) {
            return false;
        }
    }

    boolean export(String url) {
        if (!contains(url)) return false;
        String path = URI.create(url).getRawPath();
        return "/api/export".equals(path) || "/demo/api/export".equals(path)
                || "/download/install.sh".equals(path) || "/download/install.bat".equals(path);
    }
}
