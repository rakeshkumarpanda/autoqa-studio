package __PKG__.reporting;

import __PKG__.config.Config;
import org.testng.IRetryAnalyzer;
import org.testng.ITestResult;

/**
 * Runs a failed test again, RETRIES times (1 in CI, 0 locally).
 * A test that passes on a retry is reported as Flaky, never as Passed.
 */
public class RetryAnalyzer implements IRetryAnalyzer {

    private int attempts;

    @Override
    public boolean retry(ITestResult result) {
        if (attempts < Config.get().retries()) {
            attempts++;
            return true;
        }
        return false;
    }
}
