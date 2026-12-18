package __PKG__.reporting;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.SerializationFeature;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.MessageDigest;
import java.time.Instant;
import java.util.ArrayList;
import java.util.Base64;
import java.util.HexFormat;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * Writes one run in the shared results format (schema v1) and builds the HTML report.
 * Output in the report folder: results.json, junit.xml, report.html and attachments/.
 * This code never throws, so a reporting problem cannot change the test result.
 */
public final class ResultsWriter {

    private static final ObjectMapper MAPPER = new ObjectMapper().enable(SerializationFeature.INDENT_OUTPUT);
    private static final long IMAGE_LIMIT_BYTES = 20L * 1024 * 1024;

    private ResultsWriter() {
    }

    public static String testId(String key) {
        try {
            byte[] hash = MessageDigest.getInstance("SHA-1").digest(key.getBytes(StandardCharsets.UTF_8));
            return HexFormat.of().formatHex(hash).substring(0, 12);
        } catch (Exception e) {
            return Integer.toHexString(key.hashCode());
        }
    }

    /** Error text with numbers, ids and addresses removed, so the same cause groups together. */
    public static String signature(String message) {
        String first = message == null ? "" : message.split("\n", 2)[0];
        first = first.replaceAll("https?://\\S+", "<url>").replaceAll("(?i)\\b[0-9a-f]{8,}\\b", "<id>").replaceAll("\\d+", "N");
        return first.length() > 200 ? first.substring(0, 200) : first;
    }

    /** A passed final attempt after a failed one means the test is flaky. */
    public static String finalStatus(List<Map<String, Object>> attempts) {
        if (attempts.isEmpty()) {
            return "skipped";
        }
        String last = String.valueOf(attempts.get(attempts.size() - 1).get("status"));
        if ("passed".equals(last)) {
            return attempts.stream().anyMatch(a -> "failed".equals(a.get("status"))) ? "flaky" : "passed";
        }
        return last;
    }

    public static void write(String reportDir, Map<String, Object> run, List<Map<String, Object>> tests, boolean singleFile) {
        try {
            Path dir = Path.of(reportDir);
            Files.createDirectories(dir);
            Map<String, Integer> summary = new LinkedHashMap<>(Map.of("total", tests.size(), "passed", 0, "failed", 0, "flaky", 0, "skipped", 0));
            tests.forEach(t -> summary.merge(String.valueOf(t.get("status")), 1, Integer::sum));
            Map<String, Object> fullRun = new LinkedHashMap<>(run);
            fullRun.put("os", System.getProperty("os.name") + " " + System.getProperty("os.version"));
            fullRun.put("finishedAt", Instant.now().toString());
            fullRun.putAll(CiDetails.detect());
            Map<String, Object> data = new LinkedHashMap<>();
            data.put("schemaVersion", 1);
            data.put("run", fullRun);
            data.put("summary", summary);
            data.put("tests", tests);
            MAPPER.writeValue(dir.resolve("results.json").toFile(), data);
            Files.writeString(dir.resolve("junit.xml"), JunitXml.of(String.valueOf(run.get("project")), tests));
            try (InputStream shell = ResultsWriter.class.getResourceAsStream("/report-shell.html")) {
                if (shell != null) {
                    Map<String, Object> htmlData = new LinkedHashMap<>(data);
                    if (singleFile) {
                        htmlData.put("tests", inlineImages(dir, tests));
                    }
                    String json = new ObjectMapper().writeValueAsString(htmlData).replace("<", "\\u003c");
                    String html = new String(shell.readAllBytes(), StandardCharsets.UTF_8).replace("/*__RESULTS__*/", json);
                    Files.writeString(dir.resolve("report.html"), html);
                }
            }
            System.out.printf("%nReport: %s  (passed %d, failed %d, flaky %d, skipped %d)%n", dir.resolve("report.html").toAbsolutePath(),
                    summary.get("passed"), summary.get("failed"), summary.get("flaky"), summary.get("skipped"));
        } catch (Exception e) {
            System.err.println("Could not write the report: " + e.getMessage());
        }
    }

    /** Puts screenshots inside the HTML file, up to 20 MB, so one file can be shared. */
    @SuppressWarnings("unchecked")
    private static List<Map<String, Object>> inlineImages(Path dir, List<Map<String, Object>> tests) throws Exception {
        List<Map<String, Object>> copy = MAPPER.readValue(MAPPER.writeValueAsBytes(tests), List.class);
        long used = 0;
        for (Map<String, Object> test : copy) {
            for (Map<String, Object> attempt : (List<Map<String, Object>>) test.get("attempts")) {
                List<Map<String, Object>> files = new ArrayList<>();
                for (Map<String, Object> file : (List<Map<String, Object>>) attempt.get("attachments")) {
                    Path path = dir.resolve(String.valueOf(file.get("path")));
                    Map<String, Object> out = new LinkedHashMap<>(file);
                    if (String.valueOf(file.get("type")).startsWith("image/") && Files.isRegularFile(path) && used + Files.size(path) <= IMAGE_LIMIT_BYTES) {
                        used += Files.size(path);
                        out.put("path", "data:" + file.get("type") + ";base64," + Base64.getEncoder().encodeToString(Files.readAllBytes(path)));
                    }
                    files.add(out);
                }
                attempt.put("attachments", files);
            }
        }
        return copy;
    }
}
