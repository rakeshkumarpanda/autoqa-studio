"""Sample values, failure classes and Git token rules found in the v1.0.17 review."""

import pytest

from specpilot.agents.exploration import number_sample, sample_value
from specpilot.agents.triage import classify
from specpilot.connectors.vcs import account_matches, detect_provider


@pytest.mark.parametrize(("el", "want"), [
    ({"type": "number", "min": "0", "max": "9"}, "4"),
    ({"type": "number", "min": "18", "max": "75"}, "46"),
    ({"type": "number", "min": "0", "max": "1", "step": "0.05"}, "0.5"),
    ({"type": "number", "min": "-10", "max": "-5"}, "-8"),
    ({"type": "number", "min": "1", "max": "10", "step": "4"}, "5"),
    ({"type": "number", "min": "7", "max": "7"}, "7"),
    ({"type": "number", "max": "0"}, "-50"),
    ({"type": "number", "min": "1000", "max": "50000", "step": "1000"}, "25000"),
    ({"type": "number", "min": "abc", "max": "", "step": "any"}, "50.5"),
])
def test_number_samples_fit_the_field(el, want):
    assert number_sample(el) == want
    assert sample_value({"tag": "input", **el}) == want


@pytest.mark.parametrize("message", [
    "Command not found: [Errno 2] No such file or directory: 'npx'",
    "/usr/bin/python: No module named pytest",
    "browserType.launch: Executable doesn't exist at /ms-playwright/chromium",
    "'mvn' is not recognized as an internal or external command",
])
def test_a_missing_tool_is_never_a_product_defect(message):
    assert classify(message)[0] == "environment_issue"


def test_an_unrecognised_failure_waits_for_a_person():
    cls, reason = classify("something nobody has seen before")
    assert cls == "needs_human" and "person" in reason


@pytest.mark.parametrize(("provider", "host", "url", "ok"), [
    ("github", "", "https://github.com/a/b.git", True),
    ("github", "", "https://github.com.evil.test/a/b.git", False),
    ("github", "", "https://my-github.test/a/b.git", False),
    ("github", "", "https://user@evil.test/github.com/b.git", False),
    ("github", "", "http://github.com/a/b.git", False),
    ("github", "", "file:///srv/repo", False),
    ("gitlab", "https://gitlab.com", "https://gitlab.com/a/b.git", True),
    ("gitlab", "", "https://gitlab.com/a/b.git", True),
    ("gitlab", "https://gitlab.com", "https://git.unknown.test/a/b.git", False),
    ("gitlab", "https://git.corp.test", "https://git.corp.test/a/b.git", True),
    ("gitlab", "https://git.corp.test", "https://git.corp.test:8443/a/b.git", False),
    ("gitlab", "https://git.corp.test", "https://gitlab.com/a/b.git", False),
    ("azure", "", "https://dev.azure.com/o/p/_git/r", True),
    ("bitbucket", "", "https://bitbucket.org/a/b.git", True),
])
def test_a_token_only_goes_to_its_own_host(provider, host, url, ok):
    assert account_matches(provider, host, url) is ok


def test_lookalike_hosts_are_not_a_known_provider():
    assert detect_provider("https://github.com/a/b") == "github"
    assert detect_provider("https://github.com.evil.test/a/b") == "gitlab"


def test_a_file_that_is_not_excel_gets_a_plain_message():
    import pytest

    from specpilot.exports.excel import read_review

    with pytest.raises(ValueError, match="could not be read as an Excel workbook"):
        read_review(b"not a workbook", ["key"])
