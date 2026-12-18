package __PKG__.reporting;

import java.util.LinkedHashMap;
import java.util.Map;

/** Reads the CI system, build link, branch and commit from the variables each CI system sets. */
final class CiDetails {

    private CiDetails() {
    }

    static Map<String, String> detect() {
        Map<String, String> out = new LinkedHashMap<>();
        if (has("GITHUB_ACTIONS")) {
            put(out, "GitHub Actions", env("GITHUB_SERVER_URL") + "/" + env("GITHUB_REPOSITORY") + "/actions/runs/" + env("GITHUB_RUN_ID"), env("GITHUB_RUN_NUMBER"), env("GITHUB_REF_NAME"), env("GITHUB_SHA"));
        } else if (has("GITLAB_CI")) {
            put(out, "GitLab CI", env("CI_PIPELINE_URL"), env("CI_PIPELINE_ID"), env("CI_COMMIT_REF_NAME"), env("CI_COMMIT_SHA"));
        } else if (has("TF_BUILD")) {
            put(out, "Azure Pipelines", env("SYSTEM_COLLECTIONURI") + env("SYSTEM_TEAMPROJECT") + "/_build/results?buildId=" + env("BUILD_BUILDID"), env("BUILD_BUILDNUMBER"), env("BUILD_SOURCEBRANCHNAME"), env("BUILD_SOURCEVERSION"));
        } else if (has("JENKINS_URL")) {
            put(out, "Jenkins", env("BUILD_URL"), env("BUILD_NUMBER"), has("BRANCH_NAME") ? env("BRANCH_NAME") : env("GIT_BRANCH"), env("GIT_COMMIT"));
        } else if (has("BITBUCKET_BUILD_NUMBER")) {
            put(out, "Bitbucket Pipelines", "https://bitbucket.org/" + env("BITBUCKET_REPO_FULL_NAME") + "/pipelines/results/" + env("BITBUCKET_BUILD_NUMBER"), env("BITBUCKET_BUILD_NUMBER"), env("BITBUCKET_BRANCH"), env("BITBUCKET_COMMIT"));
        } else {
            put(out, has("CI") ? "CI" : "", "", "", "", "");
        }
        return out;
    }

    private static void put(Map<String, String> out, String provider, String url, String build, String branch, String commit) {
        out.put("ciProvider", provider);
        out.put("ciUrl", url);
        out.put("buildId", build);
        out.put("branch", branch);
        out.put("commit", commit);
    }

    private static boolean has(String name) {
        return System.getenv(name) != null && !System.getenv(name).isBlank();
    }

    private static String env(String name) {
        String value = System.getenv(name);
        return value == null ? "" : value;
    }
}
