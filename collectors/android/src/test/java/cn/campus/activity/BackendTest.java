package cn.campus.activity;

import org.junit.Test;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertThrows;

public class BackendTest {
    @Test public void normalizesApiSuffixAndSupportsLocalDevelopmentServers() {
        assertEquals("http://10.0.2.2:5000", Backend.server("http://10.0.2.2:5000/api/"));
        for (String host : new String[]{"localhost", "127.0.0.1", "192.168.1.3", "172.31.0.5", "test.local",
                "[::1]", "[fd12::1]", "[fe80::1]"}) {
            String local = "http://" + host + ":5000/pearl";
            assertEquals(local, Backend.server(local + "/api/"));
        }
        for (String host : new String[]{"example.org", "campusai.campus3ai.xyz", "172.32.0.1",
                "127.0.0.1.example.org", "localhost.example.org", "[2001:db8::1]", "[fc::1]", "[fd::1]"}) {
            assertThrows(IllegalArgumentException.class, () -> Backend.server("http://" + host + "/pearl"));
        }
    }

    @Test public void acceptsOnlyExactRootAndPearlApiPrefixes() {
        String origin = "https://campusai.campus3ai.xyz";
        for (String prefix : new String[]{"", "/pearl"}) {
            for (String suffix : new String[]{"", "/", "/api", "/api/"}) {
                assertEquals(origin + prefix, Backend.server(origin + prefix + suffix));
            }
        }
        for (String path : new String[]{"/journal", "/pearl-old", "/Pearl", "/pearl//", "//pearl", "/api//",
                "/pearl/activity/day", "/pearl/api/login", "/pearl/api//", "/pearl/api/api", "/pearl/../api",
                "/%70earl", "/pearl%2Fapi", "/pearl/%2e", "/pearl?server=other", "/pearl/#fragment",
                "/pearl/api?", "/pearl/api/#", "/?x", "/#"}) {
            assertThrows(path, IllegalArgumentException.class, () -> Backend.server(origin + path));
        }
    }

    @Test public void titleLimitPreservesSupplementaryCharacters() {
        assertEquals("阅📚", Backend.limit("阅📚读", 2));
    }

    @Test public void acceptsChineseKeyboardPunctuationInTheServerAuthority() {
        assertEquals("http://127.0.0.1:52863", Backend.server("http：//127。0。0．1：52863/api/"));
        assertEquals("https://example.org/pearl", Backend.server("https：//example。org/pearl/api/"));
        assertThrows(IllegalArgumentException.class, () -> Backend.server("https：//example。org/课程。资料"));
        assertThrows(IllegalArgumentException.class, () -> Backend.server("http：//example。org"));
        assertThrows(IllegalArgumentException.class, () -> Backend.server("http：//user@127。0。0。1：52863"));
    }

    @Test public void bridgeRoutesStayInsideTheCampusApi() throws Exception {
        assertEquals("/activity/day?date=2026-12-10&include=project_timeline",
                Backend.clientPath("GET", "/activity/day?date=2026-12-10&include=project_timeline"));
        assertEquals("/ai/daily-settings", Backend.clientPath("PUT", "/ai/daily-settings"));
        assertEquals("/ai/chat", Backend.clientPath("POST", "/ai/chat"));
        for (String blocked : new String[]{"https://elsewhere.invalid/activity/day", "//elsewhere.invalid/activity/day",
                "/activity/../user/profile", "/activity/%2e%2e/user/profile", "/activity/day#fragment",
                "/api/activity/day", "/pearl/api/activity/day"}) {
            assertEquals(403, assertThrows(Backend.HttpError.class, () -> Backend.clientPath("GET", blocked)).status);
        }
        assertEquals(403, assertThrows(Backend.HttpError.class, () -> Backend.clientPath("POST", "/login")).status);
        assertEquals(405, assertThrows(Backend.HttpError.class, () -> Backend.clientPath("PATCH", "/activity/day")).status);
    }

    @Test public void projectRulesAllowListSaveAndDeleteByIdOnly() throws Exception {
        String rules = "/activity/rules";
        assertEquals(rules, Backend.clientPath("GET", rules));
        assertEquals(rules, Backend.clientPath("POST", rules));
        assertEquals(rules + "/9", Backend.clientPath("DELETE", rules + "/9"));
        for (String method : new String[]{"DELETE", "PUT"}) {
            assertEquals(403, assertThrows(Backend.HttpError.class, () -> Backend.clientPath(method, rules)).status);
        }
        for (String method : new String[]{"GET", "POST", "PUT"}) {
            assertEquals(403, assertThrows(Backend.HttpError.class, () -> Backend.clientPath(method, rules + "/9")).status);
        }
        for (String path : new String[]{rules + "/", rules + "-other", "/activity/events"}) {
            assertEquals(403, assertThrows(Backend.HttpError.class, () -> Backend.clientPath("GET", path)).status);
        }
    }

    @Test public void correctionsAndManualEditsAllowOnlyTheirExactRoutes() throws Exception {
        assertEquals("/activity/corrections", Backend.clientPath("POST", "/activity/corrections"));
        assertEquals("/time-records", Backend.clientPath("POST", "/time-records"));
        for (String method : new String[]{"PUT", "DELETE"}) {
            assertEquals("/time-records/42", Backend.clientPath(method, "/time-records/42"));
            assertEquals(403, assertThrows(Backend.HttpError.class,
                    () -> Backend.clientPath(method, "/time-records")).status);
            assertEquals(403, assertThrows(Backend.HttpError.class,
                    () -> Backend.clientPath(method, "/time-records/other")).status);
        }
        for (String method : new String[]{"GET", "PUT", "DELETE"}) {
            assertEquals(403, assertThrows(Backend.HttpError.class,
                    () -> Backend.clientPath(method, "/activity/corrections")).status);
        }
        for (String path : new String[]{"/activity/corrections/", "/activity/corrections/1",
                "/activity/corrections?reset=true", "/activity/corrections#reset", "/activity/%63orrections",
                "///activity/corrections", "/activity/../activity/corrections", "/time-records/42"}) {
            assertEquals(403, assertThrows(Backend.HttpError.class, () -> Backend.clientPath("POST", path)).status);
        }
    }
}
