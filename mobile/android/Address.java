package org.jarvis.personal;
import java.util.Locale;

final class Address {
    static String parse(String raw) {
        String h = raw.trim().toLowerCase(Locale.ROOT);
        if (h.length() > 253 || h.contains("xn--") ||
            !h.matches("(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\\.)+[a-z]{2,24}") ||
            h.matches(".*\\.(localhost|local|lan|internal|home|onion)")) return null;
        return "https://" + h + "/m";
    }
}