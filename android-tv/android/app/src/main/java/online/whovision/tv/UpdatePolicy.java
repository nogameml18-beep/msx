package online.whovision.tv;

import java.io.IOException;
import java.net.MalformedURLException;
import java.net.URL;
import java.security.MessageDigest;
import java.util.Locale;

/** Pure validation shared by the update bridge and its host-side unit tests. */
final class UpdatePolicy {
    private UpdatePolicy() {}

    static URL https(String value) throws IOException {
        if (value == null || value.length() > 2048 || value.matches("(?s).*\\s.*"))
            throw new MalformedURLException();
        URL url = new URL(value);
        if (!"https".equals(url.getProtocol()) || url.getHost().isEmpty()
                || url.getUserInfo() != null || url.getRef() != null) throw new MalformedURLException();
        return url;
    }

    static boolean redirect(int status) {
        return status == 301 || status == 302 || status == 303 || status == 307 || status == 308;
    }

    static URL redirectTo(URL origin, String location) throws IOException {
        if (location == null || location.isEmpty()) throw new MalformedURLException();
        URL target = https(new URL(origin, location).toExternalForm());
        String sourceHost = origin.getHost().toLowerCase(Locale.ROOT);
        String host = target.getHost().toLowerCase(Locale.ROOT);
        if ((sourceHost.equals("github.com") || sourceHost.endsWith(".githubusercontent.com"))
                && !(host.equals("github.com") || host.equals("release-assets.githubusercontent.com")
                    || host.equals("objects.githubusercontent.com")))
            throw new MalformedURLException();
        return target;
    }

    static long contentLength(String value) throws IOException {
        if (value == null) return -1;
        if (!value.matches("[0-9]{1,18}")) throw new IOException();
        return Long.parseLong(value);
    }

    static String hash(String value) {
        if (value == null || value.isEmpty()) return "";
        if (!value.matches("[a-fA-F0-9]{64}")) throw new SecurityException();
        return value.toLowerCase(Locale.ROOT);
    }

    static boolean acceptsDigest(String expected, byte[] actual) {
        if (expected.isEmpty()) return true;
        byte[] bytes = new byte[32];
        for (int i = 0; i < bytes.length; i++)
            bytes[i] = (byte) Integer.parseInt(expected.substring(i * 2, i * 2 + 2), 16);
        return MessageDigest.isEqual(bytes, actual);
    }
}
