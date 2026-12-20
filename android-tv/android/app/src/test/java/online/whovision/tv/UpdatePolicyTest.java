package online.whovision.tv;

import static org.junit.Assert.*;
import java.io.IOException;
import java.net.URL;
import java.security.MessageDigest;
import org.junit.Test;

public class UpdatePolicyTest {
    @Test public void followsGitHubReleaseRedirectWithoutExposingAppCredentials() throws Exception {
        URL from = UpdatePolicy.https("https://github.com/nogameml18-beep/msx/releases/download/android-v1.1.1-b3/WhoVision-AndroidTV-stable.apk");
        URL to = UpdatePolicy.redirectTo(from, "https://release-assets.githubusercontent.com/asset?sig=fixture");
        assertEquals("release-assets.githubusercontent.com", to.getHost());
        assertTrue(UpdatePolicy.redirect(302));
        assertTrue(UpdatePolicy.redirect(308));
        assertFalse(UpdatePolicy.redirect(304));
        assertThrows(IOException.class, () -> UpdatePolicy.redirectTo(from, "http://github.com/asset.apk"));
        assertThrows(IOException.class, () -> UpdatePolicy.redirectTo(from, "https://other.example/asset.apk"));
        assertThrows(IOException.class, () -> UpdatePolicy.redirectTo(from, "https://secret@github.com/asset.apk"));
        assertThrows(IOException.class, () -> UpdatePolicy.redirectTo(from, null));
    }

    @Test public void whenConfiguredOnlyAcceptTheExactDigest() throws Exception {
        byte[] empty = MessageDigest.getInstance("SHA-256").digest(new byte[0]);
        String expected = UpdatePolicy.hash("E3B0C44298FC1C149AFBF4C8996FB92427AE41E4649B934CA495991B7852B855");
        assertTrue(UpdatePolicy.acceptsDigest(expected, empty));
        empty[0] = 0;
        assertFalse(UpdatePolicy.acceptsDigest(expected, empty));
        assertTrue(UpdatePolicy.acceptsDigest(UpdatePolicy.hash(""), empty));
        assertThrows(SecurityException.class, () -> UpdatePolicy.hash("abc"));
    }

    @Test public void validatesBoundedContentLength() throws Exception {
        assertEquals(-1L, UpdatePolicy.contentLength(null));
        assertEquals(34L, UpdatePolicy.contentLength("34"));
        assertThrows(IOException.class, () -> UpdatePolicy.contentLength("-1"));
        assertThrows(IOException.class, () -> UpdatePolicy.contentLength("9999999999999999999"));
    }
}
