"""Projects use the standard framework: wizard choices, runs and the workspace layout."""

from pathlib import Path

from specpilot.agents.execution import commands, is_standard, junit_reports
from specpilot.framework_builder.project import STANDARD_RUNNERS, standard_supported
from specpilot.wizard import MATRIX


def test_wizard_offers_only_the_standard_runner_for_ui_tools():
    for tool, langs in MATRIX.items():
        for lang, spec in langs.items():
            assert spec["runner"] == [STANDARD_RUNNERS[(tool, lang)]], (tool, lang)


def test_old_profiles_with_another_runner_keep_the_older_layout():
    assert standard_supported({"tool": "selenium", "language": "java", "runner": "testng"})
    assert not standard_supported({"tool": "selenium", "language": "java", "runner": "junit5"})
    assert not standard_supported({"tool": "selenium", "language": "typescript", "runner": "jest"})
    assert not standard_supported({"tool": "", "language": "python", "runner": "pytest"})


def test_standard_runs_use_the_framework_report(tmp_path: Path):
    profile = {"tool": "playwright", "language": "typescript", "build_tool": "npm"}
    assert commands(profile, True)[1] == ["npx", "playwright", "test"]
    assert "--reporter=junit" in commands(profile, False)[1]
    assert commands({"tool": "selenium", "language": "python", "build_tool": "pip"}, True)[1] == ["python", "-m", "pytest", "-q"]
    assert not is_standard(tmp_path)
    (tmp_path / ".autoqa-layout").write_text("standard\n")
    assert is_standard(tmp_path)
    assert junit_reports(tmp_path) == []
    (tmp_path / "reports").mkdir()
    (tmp_path / "reports" / "junit.xml").write_text("<testsuites/>")
    (tmp_path / "test-results").mkdir()
    (tmp_path / "test-results" / "old.xml").write_text("<testsuites/>")
    assert junit_reports(tmp_path) == [tmp_path / "reports" / "junit.xml"]
