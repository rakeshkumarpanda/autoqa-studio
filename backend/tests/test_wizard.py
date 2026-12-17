from specpilot import wizard


def test_cypress_offers_only_javascript_and_typescript():
    langs = wizard.options("web", "cypress")["languages"]
    assert set(langs) == {"javascript", "typescript"}


def test_api_only_has_no_ui_tool():
    assert wizard.options("api")["tools"] == []


def test_invalid_combination_is_rejected():
    errors = wizard.validate({"app_type": "web", "tool": "cypress", "language": "java", "build_tool": "maven", "runner": "testng"})
    assert errors


def test_api_library_required_for_selenium():
    errors = wizard.validate({"app_type": "both", "tool": "selenium", "language": "python", "build_tool": "pip", "runner": "pytest", "api_library": ""})
    assert any("API library" in e for e in errors)


def test_valid_combination_passes():
    assert wizard.validate({"app_type": "web", "tool": "playwright", "language": "typescript", "build_tool": "npm", "runner": "playwright-test", "api_library": "playwright-request"}) == []
