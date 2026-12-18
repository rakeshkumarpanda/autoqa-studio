package __PKG__.reporting;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** Builds junit.xml for the test tab of GitHub, GitLab, Azure, Jenkins and Bitbucket. */
final class JunitXml {

    private JunitXml() {
    }

    @SuppressWarnings("unchecked")
    static String of(String project, List<Map<String, Object>> tests) {
        Map<String, List<Map<String, Object>>> suites = new LinkedHashMap<>();
        tests.forEach(t -> suites.computeIfAbsent(String.valueOf(t.get("suite")), k -> new java.util.ArrayList<>()).add(t));
        StringBuilder xml = new StringBuilder("<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n<testsuites name=\"" + esc(project) + "\" tests=\"" + tests.size() + "\">\n");
        suites.forEach((name, list) -> {
            long failures = list.stream().filter(t -> "failed".equals(t.get("status"))).count();
            long skipped = list.stream().filter(t -> "skipped".equals(t.get("status"))).count();
            double time = list.stream().mapToLong(t -> ((Number) t.get("durationMs")).longValue()).sum() / 1000.0;
            xml.append(String.format("  <testsuite name=\"%s\" tests=\"%d\" failures=\"%d\" skipped=\"%d\" time=\"%.3f\">%n", esc(name), list.size(), failures, skipped, time));
            for (Map<String, Object> t : list) {
                xml.append(String.format("    <testcase classname=\"%s\" name=\"%s\" time=\"%.3f\">", esc(name), esc(String.valueOf(t.get("title"))), ((Number) t.get("durationMs")).longValue() / 1000.0));
                List<Map<String, Object>> attempts = (List<Map<String, Object>>) t.get("attempts");
                Map<String, Object> last = attempts.isEmpty() ? Map.of() : attempts.get(attempts.size() - 1);
                Map<String, Object> error = (Map<String, Object>) last.getOrDefault("error", Map.of());
                switch (String.valueOf(t.get("status"))) {
                    case "failed" -> xml.append("<failure message=\"").append(esc(String.valueOf(error.getOrDefault("message", "failed")).split("\n", 2)[0]))
                            .append("\">").append(esc(String.valueOf(error.getOrDefault("stack", "")))).append("</failure>");
                    case "skipped" -> xml.append("<skipped/>");
                    case "flaky" -> xml.append("<system-out>Flaky: passed on attempt ").append(attempts.size()).append("</system-out>");
                    default -> { }
                }
                xml.append("</testcase>\n");
            }
            xml.append("  </testsuite>\n");
        });
        return xml.append("</testsuites>\n").toString();
    }

    private static String esc(String text) {
        return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\"", "&quot;").replaceAll("[\\x00-\\x08\\x0B\\x0C\\x0E-\\x1F]", "");
    }
}
