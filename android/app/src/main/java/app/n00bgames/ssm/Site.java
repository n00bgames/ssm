package app.n00bgames.ssm;

import java.net.URI;

/** Only the configured HTTPS origin can navigate inside the app. */
final class Site {
    private final String host;

    Site(String origin) {
        host = URI.create(origin).getHost();
    }

    boolean contains(String url) {
        if (url == null) return false;
        try {
            URI uri = URI.create(url);
            return "https".equalsIgnoreCase(uri.getScheme()) && host.equalsIgnoreCase(uri.getHost())
                    && uri.getRawUserInfo() == null && (uri.getPort() == -1 || uri.getPort() == 443);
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
