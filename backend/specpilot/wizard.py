"""Framework wizard rules (plan section 9.1).

The wizard asks for app type, then automation tool, then offers only the
languages, build tools, runners and API libraries valid for that tool.
"""

from __future__ import annotations

# UI tools offer only the runner of the standard framework (the same one the Framework builder makes),
# so every project gets the same layout, report and CI files.
MATRIX: dict[str, dict[str, dict]] = {
    "selenium": {
        "java": {"build": ["maven", "gradle"], "runner": ["testng"], "api": ["rest-assured", "java-httpclient"], "api_required": True},
        "python": {"build": ["pip", "poetry"], "runner": ["pytest"], "api": ["requests", "httpx"], "api_required": True},
        "javascript": {"build": ["npm", "yarn", "pnpm"], "runner": ["mocha"], "api": ["axios", "supertest"], "api_required": True},
        "typescript": {"build": ["npm", "yarn", "pnpm"], "runner": ["mocha"], "api": ["axios", "supertest"], "api_required": True},
    },
    "playwright": {
        "java": {"build": ["maven", "gradle"], "runner": ["testng"], "api": ["playwright-request", "rest-assured"], "api_required": False},
        "python": {"build": ["pip", "poetry"], "runner": ["pytest"], "api": ["playwright-request", "requests"], "api_required": False},
        "javascript": {"build": ["npm", "yarn", "pnpm"], "runner": ["playwright-test"], "api": ["playwright-request"], "api_required": False},
        "typescript": {"build": ["npm", "yarn", "pnpm"], "runner": ["playwright-test"], "api": ["playwright-request"], "api_required": False},
    },
    "cypress": {
        "javascript": {"build": ["npm", "yarn", "pnpm"], "runner": ["cypress"], "api": ["cy-request"], "api_required": False},
        "typescript": {"build": ["npm", "yarn", "pnpm"], "runner": ["cypress"], "api": ["cy-request"], "api_required": False},
    },
}

# API-only projects skip the UI tool (rule 3).
API_ONLY: dict[str, dict] = {
    "java": {"build": ["maven", "gradle"], "runner": ["testng", "junit5"], "api": ["rest-assured", "java-httpclient"]},
    "python": {"build": ["pip", "poetry"], "runner": ["pytest"], "api": ["requests", "httpx"]},
    "javascript": {"build": ["npm", "yarn", "pnpm"], "runner": ["mocha", "jest"], "api": ["axios", "supertest"]},
    "typescript": {"build": ["npm", "yarn", "pnpm"], "runner": ["mocha", "jest"], "api": ["axios", "supertest"]},
}

LABELS = {
    "selenium": "Selenium", "playwright": "Playwright", "cypress": "Cypress",
    "java": "Java", "python": "Python", "javascript": "JavaScript", "typescript": "TypeScript",
    "maven": "Maven", "gradle": "Gradle", "pip": "pip", "poetry": "Poetry", "npm": "npm", "yarn": "yarn", "pnpm": "pnpm",
    "testng": "TestNG", "junit5": "JUnit 5", "pytest": "pytest", "mocha": "Mocha", "jest": "Jest", "playwright-test": "Playwright Test",
    "rest-assured": "REST Assured", "java-httpclient": "Java HttpClient", "requests": "requests", "httpx": "httpx", "axios": "axios", "supertest": "SuperTest",
    "playwright-request": "Built-in APIRequestContext / request fixture", "cy-request": "Built-in cy.request",
}
OTP_METHODS = ["manual", "totp", "mailbox", "none"]


def options(app_type: str, tool: str | None = None, language: str | None = None) -> dict:
    """Return the next valid choices for the wizard."""
    if app_type == "api":
        out: dict = {"tools": [], "languages": list(API_ONLY)}
        if language and language in API_ONLY:
            spec = API_ONLY[language]
            out.update({"build": spec["build"], "runner": spec["runner"], "api": spec["api"], "api_required": True})
        return out
    out = {"tools": list(MATRIX)}
    if tool and tool in MATRIX:
        out["languages"] = list(MATRIX[tool])
        if language and language in MATRIX[tool]:
            spec = MATRIX[tool][language]
            out.update({"build": spec["build"], "runner": spec["runner"], "api": spec["api"], "api_required": spec["api_required"] and app_type in ("both", "web")})
    return out


def validate(cfg: dict) -> list[str]:
    errors: list[str] = []
    app_type = cfg.get("app_type", "web")
    lang = cfg.get("language")
    if app_type == "api":
        spec = API_ONLY.get(lang or "")
        if not spec:
            return [f"Language must be one of {', '.join(API_ONLY)}"]
    else:
        tool = cfg.get("tool")
        if tool not in MATRIX:
            return [f"Automation tool must be one of {', '.join(MATRIX)}"]
        spec = MATRIX[tool].get(lang or "")
        if not spec:
            return [f"{LABELS[tool]} supports {', '.join(LABELS[x] for x in MATRIX[tool])} only"]
    if cfg.get("build_tool") not in spec["build"]:
        errors.append(f"Build tool must be one of {', '.join(spec['build'])}")
    if cfg.get("runner") not in spec["runner"]:
        errors.append(f"Test runner must be one of {', '.join(spec['runner'])}")
    api_required = app_type == "api" or (spec.get("api_required") and app_type == "both")
    if cfg.get("tool") == "selenium" and app_type in ("both", "api"):
        api_required = True
    if api_required and not cfg.get("api_library"):
        errors.append("API library is required for this tool")
    if cfg.get("api_library") and cfg["api_library"] not in spec["api"]:
        errors.append(f"API library must be one of {', '.join(spec['api'])}")
    for env, method in (cfg.get("otp_methods") or {}).items():
        if method not in OTP_METHODS:
            errors.append(f"OTP method for {env} must be one of {', '.join(OTP_METHODS)}")
    return errors
