package app.n00bgames.ssm;

import org.junit.Test;
import static org.junit.Assert.*;

public class SiteTest {
    private final Site site = new Site("https://ssm.example.org");

    @Test public void internalNavigationIncludesReportsAndReader() {
        assertTrue(site.contains("https://ssm.example.org/#societies?tab=stockpiles"));
        assertTrue(site.contains("https://SSM.example.org:443/issues/1"));
        assertTrue(site.contains("https://ssm.example.org/demo/"));
    }

    @Test public void onlyConfiguredOriginIsInternal() {
        for (String url : new String[]{null,"http://ssm.example.org/","https://other.example.org/",
                "https://ssm.example.org.other.org/","https://ssm.example.org:8080/",
                "https://user@ssm.example.org/","file:///example","content://example","bad url"}) {
            assertFalse(site.contains(url));
        }
    }

    @Test public void onlyKnownDownloadsAreFetchedByThePage() {
        assertTrue(site.export("https://ssm.example.org/api/export?table=transactions"));
        assertTrue(site.export("https://ssm.example.org/demo/api/export?table=balance"));
        assertTrue(site.export("https://ssm.example.org/download/install.sh"));
        assertFalse(site.export("https://other.example.org/api/export"));
        assertFalse(site.export("https://ssm.example.org/api/admin/backups/download"));
        assertFalse(site.export("https://ssm.example.org/api/export/other"));
    }
}
