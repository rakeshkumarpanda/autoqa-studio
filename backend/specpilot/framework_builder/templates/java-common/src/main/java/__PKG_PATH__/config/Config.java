package __PKG__.config;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;

/**
 * One read-only configuration for the whole framework.
 *
 * <p>Values are read in this order. The first one found wins.
 * <ol>
 *   <li>Command line options, for example {@code mvn test -Denv=staging -Dbrowser=firefox}</li>
 *   <li>Environment variables, for example {@code BROWSER=firefox}</li>
 *   <li>{@code .env} in the project root (your local secrets, never committed)</li>
 *   <li>{@code environments/<env>.env} (shared settings per environment)</li>
 *   <li>The defaults below</li>
 * </ol>
 */
public final class Config {

    private static final Config INSTANCE = new Config();

    private final Map<String, String> values = new HashMap<>();
    private final String env;

    private Config() {
        String chosen = firstNonBlank(System.getProperty("env"), System.getenv("ENV"), System.getenv("TEST_ENV"), "qa");
        this.env = chosen;
        values.putAll(readEnvFile(Path.of("environments", chosen + ".env")));
        values.putAll(readEnvFile(Path.of(".env")));
        values.putAll(System.getenv());
        // Command line options use camel case names, for example -DbaseUrl or -Dbrowser.
        for (String key : List.of("BASE_URL", "BROWSER", "HEADLESS", "GRID_URL", "TIMEOUT_MS", "RETRIES", "REPORT_DIR", "REPORT_SINGLE_FILE")) {
            String property = System.getProperty(camelCase(key));
            if (property != null && !property.isBlank()) {
                values.put(key, property);
            }
        }
    }

    public static Config get() {
        return INSTANCE;
    }

    public String env() { return env; }
    public String baseUrl() { return text("BASE_URL", ""); }
    public String browser() { return text("BROWSER", "chrome").toLowerCase(Locale.ROOT); }
    public boolean headless() { return flag("HEADLESS", true); }
    public String gridUrl() { return text("GRID_URL", ""); }
    public int timeoutMs() { return number("TIMEOUT_MS", 30_000); }
    public int retries() { return number("RETRIES", flag("CI", false) ? 1 : 0); }
    public String username() { return text("TEST_USERNAME", ""); }
    public String password() { return text("TEST_PASSWORD", ""); }
    public String reportDir() { return text("REPORT_DIR", "reports"); }
    public boolean reportSingleFile() { return flag("REPORT_SINGLE_FILE", false); }

    /** Any other setting by name, or the fallback when it is not set. */
    public String text(String key, String fallback) {
        String value = values.get(key);
        return value == null || value.isBlank() ? fallback : value.trim();
    }

    /** Stops early with a clear message when a required setting is missing. */
    public String require(String key) {
        String value = text(key, "");
        if (value.isEmpty()) {
            throw new IllegalStateException("Missing setting " + key + ". Add it to environments/" + env + ".env, to .env, or as an environment variable.");
        }
        return value;
    }

    /** The settings with secrets hidden, safe to log. */
    public Map<String, String> masked() {
        Map<String, String> out = new HashMap<>();
        values.forEach((k, v) -> out.put(k, k.matches("(?i).*(pass|token|secret|key).*") ? "********" : v));
        return out;
    }

    private int number(String key, int fallback) {
        try {
            return Integer.parseInt(text(key, String.valueOf(fallback)));
        } catch (NumberFormatException e) {
            return fallback;
        }
    }

    private boolean flag(String key, boolean fallback) {
        String value = text(key, "");
        return value.isEmpty() ? fallback : value.matches("(?i)1|true|yes|on");
    }

    private static Map<String, String> readEnvFile(Path file) {
        Map<String, String> out = new HashMap<>();
        if (!Files.exists(file)) {
            return out;
        }
        try {
            for (String raw : Files.readAllLines(file)) {
                String line = raw.trim();
                int at = line.indexOf('=');
                if (line.isEmpty() || line.startsWith("#") || at < 1) {
                    continue;
                }
                out.put(line.substring(0, at).trim(), line.substring(at + 1).trim().replaceAll("^['\"]|['\"]$", ""));
            }
        } catch (IOException e) {
            throw new IllegalStateException("Could not read " + file, e);
        }
        return out;
    }

    private static String camelCase(String key) {
        String[] parts = key.toLowerCase(Locale.ROOT).split("_");
        StringBuilder out = new StringBuilder(parts[0]);
        for (int i = 1; i < parts.length; i++) {
            out.append(Character.toUpperCase(parts[i].charAt(0))).append(parts[i].substring(1));
        }
        return out.toString();
    }

    private static String firstNonBlank(String... options) {
        for (String option : options) {
            if (option != null && !option.isBlank()) {
                return option.trim();
            }
        }
        return "";
    }
}
