package __PKG__.reporting;

import __PKG__.config.Config;
import java.time.Instant;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.stream.Collectors;
import org.testng.IExecutionListener;
import org.testng.ITestListener;
import org.testng.ITestResult;

/**
 * Collects every attempt of every test and writes the shared report when the run ends.
 * TestNG marks a retried attempt as skipped with wasRetried() true. It is counted as a failed attempt.
 */
public class ReportListener implements ITestListener, IExecutionListener {

    private static final Map<String, List<ITestResult>> ATTEMPTS = new ConcurrentHashMap<>();
    private static final Map<String, Integer> COUNTS = new ConcurrentHashMap<>();
    private static volatile Instant startedAt = Instant.now();

    /** One key per test method and parameters. */
    static String key(ITestResult result) {
        String params = result.getParameters().length == 0 ? "" : Arrays.toString(result.getParameters());
        return result.getMethod().getQualifiedName() + params;
    }

    static int attemptIndex(ITestResult result) {
        Object index = result.getAttribute("autoqa.attempt");
        return index == null ? 0 : (Integer) index;
    }

    @Override
    public void onExecutionStart() {
        startedAt = Instant.now();
    }

    @Override
    public void onTestStart(ITestResult result) {
        String key = key(result);
        int index = COUNTS.merge(key, 1, Integer::sum) - 1;
        result.setAttribute("autoqa.attempt", index);
    }

    @Override
    public void onTestSuccess(ITestResult result) {
        record(result);
    }

    @Override
    public void onTestFailure(ITestResult result) {
        record(result);
    }

    @Override
    public void onTestSkipped(ITestResult result) {
        record(result);
    }

    private void record(ITestResult result) {
        ATTEMPTS.computeIfAbsent(key(result), k -> java.util.Collections.synchronizedList(new ArrayList<>())).add(result);
    }

    @Override
    public void onExecutionFinish() {
        List<Map<String, Object>> tests = new ArrayList<>();
        ATTEMPTS.forEach((key, results) -> tests.add(toTest(key, new ArrayList<>(results))));
        Config config = Config.get();
        Map<String, Object> run = new LinkedHashMap<>();
        run.put("project", "__PROJECT_NAME__");
        run.put("tool", "__TOOL__");
        run.put("language", "Java");
        run.put("env", config.env());
        run.put("baseUrl", config.baseUrl());
        run.put("browser", Map.of("name", config.browser(), "headless", config.headless()));
        run.put("startedAt", startedAt.toString());
        run.put("durationMs", Instant.now().toEpochMilli() - startedAt.toEpochMilli());
        ResultsWriter.write(config.reportDir(), run, tests, config.reportSingleFile());
    }

    private static Map<String, Object> toTest(String key, List<ITestResult> results) {
        results.sort((a, b) -> Integer.compare(attemptIndex(a), attemptIndex(b)));
        ITestResult last = results.get(results.size() - 1);
        List<Map<String, Object>> attempts = new ArrayList<>();
        long total = 0;
        for (ITestResult r : results) {
            long duration = Math.max(0, r.getEndMillis() - r.getStartMillis());
            total += duration;
            String status = switch (r.getStatus()) {
                case ITestResult.SUCCESS -> "passed";
                case ITestResult.SKIP -> r.wasRetried() ? "failed" : "skipped";
                default -> "failed";
            };
            Map<String, Object> attempt = new LinkedHashMap<>();
            attempt.put("index", attemptIndex(r));
            attempt.put("status", status);
            attempt.put("durationMs", duration);
            Throwable error = r.getThrowable();
            if (error != null && !"passed".equals(status)) {
                String message = String.valueOf(error.getMessage() == null ? error.getClass().getSimpleName() : error.getMessage());
                attempt.put("error", Map.of("message", message, "stack", stackOf(error), "signature", ResultsWriter.signature(message)));
            }
            attempt.put("attachments", Attachments.files(r));
            attempts.add(attempt);
        }
        String description = last.getMethod().getDescription();
        String title = description != null && !description.isBlank() ? description : readable(last.getMethod().getMethodName());
        Map<String, Object> test = new LinkedHashMap<>();
        test.put("id", ResultsWriter.testId(key));
        test.put("title", title);
        test.put("fullTitle", key);
        test.put("suite", last.getTestClass().getRealClass().getSimpleName());
        test.put("file", last.getTestClass().getName());
        test.put("status", ResultsWriter.finalStatus(attempts));
        test.put("durationMs", total);
        test.put("tags", Arrays.stream(last.getMethod().getGroups()).map(g -> "@" + g).collect(Collectors.toList()));
        test.put("attempts", attempts);
        test.put("steps", Attachments.steps(last));
        return test;
    }

    /** userCanSignIn becomes "user can sign in". */
    private static String readable(String methodName) {
        return methodName.replaceAll("([a-z0-9])([A-Z])", "$1 $2").toLowerCase();
    }

    private static String stackOf(Throwable error) {
        StringBuilder out = new StringBuilder(error.toString());
        for (StackTraceElement line : error.getStackTrace()) {
            out.append("\n    at ").append(line);
            if (out.length() > 6000) {
                break;
            }
        }
        return out.toString();
    }
}
