package __PKG__.utils;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Text helpers for comparing what the app shows with what a test expects. */
public final class StringUtils {

    private StringUtils() {
    }

    /** Trims and turns runs of spaces, tabs and new lines into one space. */
    public static String normalizeSpace(String text) {
        return text == null ? "" : text.replaceAll("\\s+", " ").trim();
    }

    public static boolean equalsIgnoreCase(String a, String b) {
        return normalizeSpace(a).equalsIgnoreCase(normalizeSpace(b));
    }

    /** Reads a price such as "$1,299.50", "Rs. 1,299" or "1.299,50 EUR" as a number. */
    public static double parseAmount(String text) {
        String cleaned = text.replaceAll("[^\\d.,-]", "");
        if (cleaned.isEmpty()) {
            throw new IllegalArgumentException("No amount found in \"" + text + "\"");
        }
        int lastComma = cleaned.lastIndexOf(',');
        int lastDot = cleaned.lastIndexOf('.');
        boolean decimalIsComma = lastComma > lastDot && cleaned.length() - lastComma <= 3;
        String normal = decimalIsComma ? cleaned.replace(".", "").replace(',', '.') : cleaned.replace(",", "");
        return Double.parseDouble(normal);
    }

    /** All numbers in a text, for example "Showing 1 to 10 of 52" gives [1, 10, 52]. */
    public static List<Double> extractNumbers(String text) {
        List<Double> out = new ArrayList<>();
        Matcher matcher = Pattern.compile("-?\\d+(?:\\.\\d+)?").matcher(text);
        while (matcher.find()) {
            out.add(Double.parseDouble(matcher.group()));
        }
        return out;
    }

    public static String toKebabCase(String text) {
        return text.replaceAll("([a-z])([A-Z])", "$1-$2").replaceAll("[^a-zA-Z0-9]+", "-").replaceAll("^-|-$", "").toLowerCase();
    }

    public static String toCamelCase(String text) {
        String[] parts = text.toLowerCase().split("[^a-z0-9]+");
        StringBuilder out = new StringBuilder();
        for (String part : parts) {
            if (part.isEmpty()) {
                continue;
            }
            out.append(out.length() == 0 ? part : Character.toUpperCase(part.charAt(0)) + part.substring(1));
        }
        return out.toString();
    }

    public static String truncate(String text, int max) {
        return text.length() <= max ? text : text.substring(0, max - 3) + "...";
    }

    /** Shows only the last characters, for logging values such as card or account numbers. */
    public static String maskValue(String text, int visible) {
        if (text.length() <= visible) {
            return "*".repeat(text.length());
        }
        return "*".repeat(text.length() - visible) + text.substring(text.length() - visible);
    }

    /** Replaces {name} placeholders, for example fillTemplate("Hi {user}", Map.of("user", "Asha")). */
    public static String fillTemplate(String template, Map<String, ?> values) {
        Matcher matcher = Pattern.compile("\\{(\\w+)}").matcher(template);
        StringBuilder out = new StringBuilder();
        while (matcher.find()) {
            Object value = values.get(matcher.group(1));
            matcher.appendReplacement(out, Matcher.quoteReplacement(value == null ? matcher.group() : value.toString()));
        }
        matcher.appendTail(out);
        return out.toString();
    }
}
