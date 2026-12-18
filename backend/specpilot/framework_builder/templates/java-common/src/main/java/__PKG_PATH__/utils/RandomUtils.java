package __PKG__.utils;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.ThreadLocalRandom;

/** Random values for unique test data. Use uniqueSuffix() so parallel tests never clash. */
public final class RandomUtils {

    private static final String LETTERS = "abcdefghijklmnopqrstuvwxyz";
    private static final String DIGITS = "0123456789";

    private RandomUtils() {
    }

    public static int randomInt(int min, int max) {
        return ThreadLocalRandom.current().nextInt(min, max + 1);
    }

    public static double randomDecimal(double min, double max, int decimals) {
        double value = ThreadLocalRandom.current().nextDouble(min, max);
        double factor = Math.pow(10, decimals);
        return Math.round(value * factor) / factor;
    }

    public static boolean randomBoolean() {
        return ThreadLocalRandom.current().nextBoolean();
    }

    public static <T> T randomItem(List<T> items) {
        if (items.isEmpty()) {
            throw new IllegalArgumentException("randomItem needs at least one item");
        }
        return items.get(ThreadLocalRandom.current().nextInt(items.size()));
    }

    public static <T> List<T> shuffled(List<T> items) {
        List<T> out = new ArrayList<>(items);
        Collections.shuffle(out);
        return out;
    }

    public static String randomString(int length, String alphabet) {
        StringBuilder out = new StringBuilder(length);
        for (int i = 0; i < length; i++) {
            out.append(alphabet.charAt(ThreadLocalRandom.current().nextInt(alphabet.length())));
        }
        return out.toString();
    }

    public static String randomString(int length) {
        return randomString(length, LETTERS);
    }

    public static String randomDigits(int length) {
        return randomString(length, DIGITS);
    }

    public static String randomAlphanumeric(int length) {
        return randomString(length, LETTERS + LETTERS.toUpperCase() + DIGITS);
    }

    public static String uuid() {
        return UUID.randomUUID().toString();
    }

    /** Short value that is unique per run. */
    public static String uniqueSuffix() {
        return Long.toString(System.currentTimeMillis(), 36) + randomDigits(4);
    }
}
