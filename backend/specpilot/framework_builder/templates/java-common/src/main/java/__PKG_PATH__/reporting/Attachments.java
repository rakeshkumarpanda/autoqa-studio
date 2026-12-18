package __PKG__.reporting;

import __PKG__.config.Config;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import org.testng.ITestResult;
import org.testng.Reporter;

/**
 * Files and steps saved during a test attempt, for the report.
 * Data is kept on the TestNG result of the attempt, so parallel tests never mix.
 */
public final class Attachments {

    static final String FILES = "autoqa.attachments";
    static final String STEPS = "autoqa.steps";

    private Attachments() {
    }

    /** Saves a file, for example a failure screenshot, into reports/attachments/<test>/. */
    public static void attach(ITestResult result, String name, byte[] body, String type) {
        try {
            String id = ResultsWriter.testId(ReportListener.key(result));
            int attempt = ReportListener.attemptIndex(result);
            Path folder = Path.of(Config.get().reportDir(), "attachments", id);
            Files.createDirectories(folder);
            String fileName = attempt + "-" + name.replaceAll("[^\\w.-]+", "-");
            Files.write(folder.resolve(fileName), body);
            files(result).add(Map.of("name", name, "type", type, "path", "attachments/" + id + "/" + fileName));
        } catch (IOException | RuntimeException e) {
            // A missing attachment must never fail a test.
        }
    }

    /** Adds a readable step, for example "Click Login button", to the current test. */
    public static void step(String title) {
        ITestResult result = Reporter.getCurrentTestResult();
        if (result != null) {
            steps(result).add(Map.of("title", title, "durationMs", 0, "status", "passed"));
        }
    }

    @SuppressWarnings("unchecked")
    static List<Map<String, String>> files(ITestResult result) {
        Object list = result.getAttribute(FILES);
        if (list == null) {
            list = new ArrayList<Map<String, String>>();
            result.setAttribute(FILES, list);
        }
        return (List<Map<String, String>>) list;
    }

    @SuppressWarnings("unchecked")
    static List<Map<String, Object>> steps(ITestResult result) {
        Object list = result.getAttribute(STEPS);
        if (list == null) {
            list = new ArrayList<Map<String, Object>>();
            result.setAttribute(STEPS, list);
        }
        return (List<Map<String, Object>>) list;
    }
}
