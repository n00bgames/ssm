package app.n00bgames.ssm;

import org.junit.Test;
import static org.junit.Assert.*;

public class SiteTest {
    private final Site site = new Site("https://ssm.example.org");

    @Test public void normalizesServerBeforeSavingOrChoosingProfile() {
        Site alias = new Site("  HTTPS://SSM.Example.org:443/  ");
        assertEquals(site.origin, alias.origin);
        assertEquals(site.profileName(), alias.profileName());
        assertEquals("https://[::1]:8443", new Site("https://[::1]:8443/").origin);
        assertEquals("https://192.168.1.1", new Site("https://192.168.1.1").origin);
    }

    @Test public void customPortScopesNavigationProfilesAndDownloads() {
        Site other = new Site("https://ssm.example.org:8443");
        assertNotEquals(site.profileName(), other.profileName());
        assertNotEquals(other.profileName(), new Site("https://another.example.org:8443").profileName());
        assertTrue(other.export(other.origin + "/api/export?table=stock"));
        assertFalse(other.export(site.origin + "/api/export"));
        assertFalse(other.contains(site.origin));
    }

    @Test public void rejectUnsafeOrAmbiguousServerAddresses() {
        for (String url : new String[]{"", "example.org", "http://example.org", "https:example.org",
                "https://user:pass@example.org", "https://example.org/path", "https://example.org?",
                "https://example.org/#", "https://example.org:0", "https://example.org:65536",
                "https://example.org:", "https://example.org.", "https://127.1", "https://0177.0.0.1",
                "https://0x7f000001", "https://0x7f.0.0.1",
                "https://example.org%2F@other.org", "https://example.org\\@other.org"}) {
            assertThrows(url, IllegalArgumentException.class, () -> new Site(url));
        }
    }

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
