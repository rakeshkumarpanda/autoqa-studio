"""New framework scaffolds for the framework wizard (plan 9.1 and 7.13.6).

Each scaffold has a build file, config, base classes, a credentials helper
that reads environment variables, and the OTP provider interface with
manual, TOTP and mailbox implementations. The manual provider asks the
AutoQA Studio app for the code at runtime, and marks the test Blocked on timeout.
"""

from __future__ import annotations

from .codegen import GenFile, java_dir, java_pkg, page_dir

BLOCKED = "SPECPILOT_BLOCKED"

# Library versions used in new scaffolds. Update here to move every new framework.
V = {
    "playwright_npm": "^1.49.0", "playwright_java": "1.49.0", "playwright_py": "1.49.0", "selenium_java": "4.27.0", "selenium_py": "4.27.1",
    "selenium_js": "^4.27.0", "testng": "7.10.2", "junit": "5.11.4", "restassured": "5.5.0", "jackson": "2.18.2", "cypress": "^13.16.0",
    "typescript": "^5.7.2", "mocha": "^10.8.2", "jest": "^29.7.0", "tsjest": "^29.2.5", "axios": "^1.7.9", "supertest": "^7.0.0", "tsnode": "^10.9.2",
}


def _pkg_json(name: str, scripts: dict, deps: dict, ts: bool) -> str:
    import json

    dev = dict(deps)
    if ts:
        dev.update({"typescript": V["typescript"], "@types/node": "^22.10.0"})
    return json.dumps({"name": name, "version": "1.0.0", "private": True, "scripts": scripts, "devDependencies": dev}, indent=2) + "\n"


# ----------------------------------------------------------------- shared OTP code per language

OTP_TS = """/**
 * OTP providers (AutoQA Studio plan 7.13.6). Pick one per environment with SP_OTP_METHOD:
 *   manual  - ask the person in the AutoQA Studio app at runtime
 *   totp    - generate codes from SP_TOTP_SECRET
 *   mailbox - read the latest code from a test mailbox or SMS API
 * Values are never logged.
 */
import { createHmac } from 'node:crypto';

export interface OtpProvider {
  getOtp(site: string): Promise<string>;
}

export class BlockedError extends Error {
  constructor(reason: string) {
    super('SPECPILOT_BLOCKED: ' + reason);
  }
}

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

export class ManualOtpProvider implements OtpProvider {
  async getOtp(site: string): Promise<string> {
    const base = process.env.SPECPILOT_URL;
    const token = process.env.SPECPILOT_RUN_TOKEN;
    if (process.env.SP_OTP_CODE) return process.env.SP_OTP_CODE;
    if (!base || !token) throw new BlockedError('needs human input: OTP for ' + site);
    const headers = { 'content-type': 'application/json', 'x-specpilot-run-token': token };
    const res = await fetch(base + '/api/runtime/requests', { method: 'POST', headers, body: JSON.stringify({ site, field_type: 'otp', reason: 'Login verification code' }) });
    const { id, timeout_seconds } = (await res.json()) as { id: number; timeout_seconds: number };
    const until = Date.now() + timeout_seconds * 1000;
    while (Date.now() < until) {
      const r = await fetch(base + '/api/runtime/requests/' + id + '/value', { headers });
      if (r.status === 200) return ((await r.json()) as { value: string }).value;
      if (r.status === 410) break;
      await sleep(2000);
    }
    throw new BlockedError('OTP not received in time for ' + site);
  }
}

export class TotpOtpProvider implements OtpProvider {
  async getOtp(): Promise<string> {
    const secret = process.env.SP_TOTP_SECRET;
    if (!secret) throw new BlockedError('SP_TOTP_SECRET is not set');
    return totp(secret);
  }
}

export class MailboxOtpProvider implements OtpProvider {
  async getOtp(site: string): Promise<string> {
    const url = process.env.SP_MAILBOX_API_URL;
    if (!url) throw new BlockedError('SP_MAILBOX_API_URL is not set');
    const until = Date.now() + Number(process.env.SP_OTP_WAIT_SECONDS ?? 120) * 1000;
    while (Date.now() < until) {
      const res = await fetch(url, { headers: { authorization: 'Bearer ' + (process.env.SP_MAILBOX_TOKEN ?? '') } });
      const text = await res.text();
      const m = text.match(/\\b(\\d{6})\\b/);
      if (m) return m[1];
      await sleep(3000);
    }
    throw new BlockedError('No OTP arrived in the test mailbox for ' + site);
  }
}

export function otpProvider(): OtpProvider {
  switch ((process.env.SP_OTP_METHOD ?? 'manual').toLowerCase()) {
    case 'totp': return new TotpOtpProvider();
    case 'mailbox': return new MailboxOtpProvider();
    default: return new ManualOtpProvider();
  }
}

function base32(s: string): Buffer {
  const alphabet = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567';
  let bits = '';
  for (const c of s.replace(/=+$/, '').toUpperCase().replace(/\\s/g, '')) bits += alphabet.indexOf(c).toString(2).padStart(5, '0');
  const bytes = [];
  for (let i = 0; i + 8 <= bits.length; i += 8) bytes.push(parseInt(bits.slice(i, i + 8), 2));
  return Buffer.from(bytes);
}

export function totp(secret: string, step = 30, digits = 6, now = Date.now()): string {
  const counter = Buffer.alloc(8);
  counter.writeBigUInt64BE(BigInt(Math.floor(now / 1000 / step)));
  const h = createHmac('sha1', base32(secret)).update(counter).digest();
  const o = h[h.length - 1] & 0xf;
  const code = ((h.readUInt32BE(o) & 0x7fffffff) % 10 ** digits).toString();
  return code.padStart(digits, '0');
}
"""

CREDS_TS = """/** Test credentials come from environment variables or the CI secret store. Never hard-code them. */
export function env(name: string): string {
  const v = process.env[name];
  if (v === undefined || v === '') throw new Error('SPECPILOT_BLOCKED: needs human input: environment variable ' + name + ' is not set');
  return v;
}

export const credentials = {
  username: () => env('SP_USERNAME'),
  password: () => env('SP_PASSWORD'),
};
"""

OTP_PY = '''"""OTP providers (AutoQA Studio plan 7.13.6). Choose with SP_OTP_METHOD: manual, totp or mailbox. Values are never logged."""

from __future__ import annotations

import os
import re
import time

import pyotp
import requests


class BlockedError(Exception):
    def __init__(self, reason: str):
        super().__init__("SPECPILOT_BLOCKED: " + reason)


class OtpProvider:
    def get_otp(self, site: str) -> str:
        raise NotImplementedError


class ManualOtpProvider(OtpProvider):
    def get_otp(self, site: str) -> str:
        if os.environ.get("SP_OTP_CODE"):
            return os.environ["SP_OTP_CODE"]
        base, token = os.environ.get("SPECPILOT_URL"), os.environ.get("SPECPILOT_RUN_TOKEN")
        if not base or not token:
            raise BlockedError(f"needs human input: OTP for {site}")
        headers = {"x-specpilot-run-token": token}
        req = requests.post(f"{base}/api/runtime/requests", json={"site": site, "field_type": "otp", "reason": "Login verification code"}, headers=headers, timeout=30).json()
        until = time.time() + req["timeout_seconds"]
        while time.time() < until:
            r = requests.get(f"{base}/api/runtime/requests/{req['id']}/value", headers=headers, timeout=30)
            if r.status_code == 200:
                return r.json()["value"]
            if r.status_code == 410:
                break
            time.sleep(2)
        raise BlockedError(f"OTP not received in time for {site}")


class TotpOtpProvider(OtpProvider):
    def get_otp(self, site: str) -> str:
        secret = os.environ.get("SP_TOTP_SECRET")
        if not secret:
            raise BlockedError("SP_TOTP_SECRET is not set")
        return pyotp.TOTP(secret).now()


class MailboxOtpProvider(OtpProvider):
    def get_otp(self, site: str) -> str:
        url = os.environ.get("SP_MAILBOX_API_URL")
        if not url:
            raise BlockedError("SP_MAILBOX_API_URL is not set")
        until = time.time() + int(os.environ.get("SP_OTP_WAIT_SECONDS", "120"))
        while time.time() < until:
            text = requests.get(url, headers={"Authorization": "Bearer " + os.environ.get("SP_MAILBOX_TOKEN", "")}, timeout=30).text
            m = re.search(r"\\b(\\d{6})\\b", text)
            if m:
                return m.group(1)
            time.sleep(3)
        raise BlockedError(f"No OTP arrived in the test mailbox for {site}")


def otp_provider() -> OtpProvider:
    method = os.environ.get("SP_OTP_METHOD", "manual").lower()
    return {"totp": TotpOtpProvider, "mailbox": MailboxOtpProvider}.get(method, ManualOtpProvider)()


def env(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise BlockedError(f"needs human input: environment variable {name} is not set")
    return value
'''


def _otp_java(pkg: str) -> list[GenFile]:
    d = "src/test/java/" + pkg.replace(".", "/") + "/support"
    return [
        GenFile(f"{d}/OtpProvider.java", f"""package {pkg}.support;

/** OTP provider (AutoQA Studio plan 7.13.6). Choose with SP_OTP_METHOD: manual, totp or mailbox. */
public interface OtpProvider {{
    String getOtp(String site);

    static OtpProvider fromEnv() {{
        String m = System.getenv().getOrDefault("SP_OTP_METHOD", "manual").toLowerCase();
        switch (m) {{
            case "totp": return new TotpOtpProvider();
            case "mailbox": return new MailboxOtpProvider();
            default: return new ManualOtpProvider();
        }}
    }}
}}
"""),
        GenFile(f"{d}/BlockedException.java", f"""package {pkg}.support;

/** Marks a step as Blocked (waiting for a person), not Failed. */
public class BlockedException extends RuntimeException {{
    public BlockedException(String reason) {{
        super("SPECPILOT_BLOCKED: " + reason);
    }}
}}
"""),
        GenFile(f"{d}/Credentials.java", f"""package {pkg}.support;

/** Credentials come from environment variables or the CI secret store. Never hard-code them. */
public final class Credentials {{
    private Credentials() {{}}

    public static String env(String name) {{
        String v = System.getenv(name);
        if (v == null || v.isEmpty()) {{
            throw new BlockedException("needs human input: environment variable " + name + " is not set");
        }}
        return v;
    }}

    public static String username() {{ return env("SP_USERNAME"); }}

    public static String password() {{ return env("SP_PASSWORD"); }}
}}
"""),
        GenFile(f"{d}/ManualOtpProvider.java", f"""package {pkg}.support;

import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Asks the person for the OTP in the AutoQA Studio app and waits. */
public class ManualOtpProvider implements OtpProvider {{
    @Override
    public String getOtp(String site) {{
        String fixed = System.getenv("SP_OTP_CODE");
        if (fixed != null && !fixed.isEmpty()) return fixed;
        String base = System.getenv("SPECPILOT_URL");
        String token = System.getenv("SPECPILOT_RUN_TOKEN");
        if (base == null || token == null) throw new BlockedException("needs human input: OTP for " + site);
        try {{
            HttpClient http = HttpClient.newHttpClient();
            String body = "{{\\"site\\":\\"" + site.replace("\\"", "") + "\\",\\"field_type\\":\\"otp\\",\\"reason\\":\\"Login verification code\\"}}";
            HttpResponse<String> created = http.send(HttpRequest.newBuilder(URI.create(base + "/api/runtime/requests"))
                .header("content-type", "application/json").header("x-specpilot-run-token", token)
                .POST(HttpRequest.BodyPublishers.ofString(body)).build(), HttpResponse.BodyHandlers.ofString());
            Matcher id = Pattern.compile("\\"id\\"\\\\s*:\\\\s*(\\\\d+)").matcher(created.body());
            Matcher to = Pattern.compile("\\"timeout_seconds\\"\\\\s*:\\\\s*(\\\\d+)").matcher(created.body());
            if (!id.find()) throw new BlockedException("could not create OTP request");
            long until = System.currentTimeMillis() + (to.find() ? Long.parseLong(to.group(1)) : 180) * 1000L;
            while (System.currentTimeMillis() < until) {{
                HttpResponse<String> r = http.send(HttpRequest.newBuilder(URI.create(base + "/api/runtime/requests/" + id.group(1) + "/value"))
                    .header("x-specpilot-run-token", token).GET().build(), HttpResponse.BodyHandlers.ofString());
                if (r.statusCode() == 200) {{
                    Matcher v = Pattern.compile("\\"value\\"\\\\s*:\\\\s*\\"([^\\"]*)\\"").matcher(r.body());
                    if (v.find()) return v.group(1);
                }}
                if (r.statusCode() == 410) break;
                Thread.sleep(2000);
            }}
        }} catch (java.io.IOException | InterruptedException e) {{
            throw new BlockedException("OTP request failed: " + e.getMessage());
        }}
        throw new BlockedException("OTP not received in time for " + site);
    }}
}}
"""),
        GenFile(f"{d}/TotpOtpProvider.java", f"""package {pkg}.support;

import javax.crypto.Mac;
import javax.crypto.spec.SecretKeySpec;
import java.nio.ByteBuffer;

/** Generates RFC 6238 codes from SP_TOTP_SECRET (base32). */
public class TotpOtpProvider implements OtpProvider {{
    @Override
    public String getOtp(String site) {{
        String secret = System.getenv("SP_TOTP_SECRET");
        if (secret == null || secret.isEmpty()) throw new BlockedException("SP_TOTP_SECRET is not set");
        return code(secret, System.currentTimeMillis());
    }}

    public static String code(String secret, long nowMillis) {{
        try {{
            byte[] key = base32(secret);
            byte[] counter = ByteBuffer.allocate(8).putLong(nowMillis / 1000L / 30L).array();
            Mac mac = Mac.getInstance("HmacSHA1");
            mac.init(new SecretKeySpec(key, "HmacSHA1"));
            byte[] h = mac.doFinal(counter);
            int o = h[h.length - 1] & 0xf;
            int bin = ((h[o] & 0x7f) << 24) | ((h[o + 1] & 0xff) << 16) | ((h[o + 2] & 0xff) << 8) | (h[o + 3] & 0xff);
            return String.format("%06d", bin % 1_000_000);
        }} catch (Exception e) {{
            throw new IllegalStateException(e);
        }}
    }}

    private static byte[] base32(String s) {{
        String alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
        StringBuilder bits = new StringBuilder();
        for (char c : s.replace("=", "").replace(" ", "").toUpperCase().toCharArray()) {{
            String b = Integer.toBinaryString(alphabet.indexOf(c));
            bits.append("00000".substring(b.length())).append(b);
        }}
        byte[] out = new byte[bits.length() / 8];
        for (int i = 0; i < out.length; i++) out[i] = (byte) Integer.parseInt(bits.substring(i * 8, i * 8 + 8), 2);
        return out;
    }}
}}
"""),
        GenFile(f"{d}/MailboxOtpProvider.java", f"""package {pkg}.support;

import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Reads the newest 6 digit code from a test mailbox or SMS API (SP_MAILBOX_API_URL). */
public class MailboxOtpProvider implements OtpProvider {{
    @Override
    public String getOtp(String site) {{
        String url = System.getenv("SP_MAILBOX_API_URL");
        if (url == null) throw new BlockedException("SP_MAILBOX_API_URL is not set");
        long wait = Long.parseLong(System.getenv().getOrDefault("SP_OTP_WAIT_SECONDS", "120"));
        long until = System.currentTimeMillis() + wait * 1000L;
        HttpClient http = HttpClient.newHttpClient();
        try {{
            while (System.currentTimeMillis() < until) {{
                String body = http.send(HttpRequest.newBuilder(URI.create(url))
                    .header("Authorization", "Bearer " + System.getenv().getOrDefault("SP_MAILBOX_TOKEN", "")).GET().build(),
                    HttpResponse.BodyHandlers.ofString()).body();
                Matcher m = Pattern.compile("\\\\b(\\\\d{{6}})\\\\b").matcher(body);
                if (m.find()) return m.group(1);
                Thread.sleep(3000);
            }}
        }} catch (java.io.IOException | InterruptedException e) {{
            throw new BlockedException("Mailbox read failed: " + e.getMessage());
        }}
        throw new BlockedException("No OTP arrived in the test mailbox for " + site);
    }}
}}
"""),
    ]


def _pom(pkg: str, deps: list[tuple[str, str, str]], name: str) -> str:
    dep_xml = "\n".join(f"""        <dependency>
            <groupId>{g}</groupId>
            <artifactId>{a}</artifactId>
            <version>{v}</version>
            <scope>test</scope>
        </dependency>""" for g, a, v in deps)
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<project xmlns="http://maven.apache.org/POM/4.0.0" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
         xsi:schemaLocation="http://maven.apache.org/POM/4.0.0 https://maven.apache.org/xsd/maven-4.0.0.xsd">
    <modelVersion>4.0.0</modelVersion>
    <groupId>{pkg}</groupId>
    <artifactId>{name}</artifactId>
    <version>1.0.0</version>
    <properties>
        <maven.compiler.release>17</maven.compiler.release>
        <project.build.sourceEncoding>UTF-8</project.build.sourceEncoding>
    </properties>
    <dependencies>
{dep_xml}
    </dependencies>
    <build>
        <plugins>
            <plugin>
                <groupId>org.apache.maven.plugins</groupId>
                <artifactId>maven-surefire-plugin</artifactId>
                <version>3.5.2</version>
            </plugin>
        </plugins>
    </build>
</project>
"""


def _gradle(deps: list[tuple[str, str, str]], junit: bool) -> str:
    lines = "\n".join(f"    testImplementation '{g}:{a}:{v}'" for g, a, v in deps)
    return f"""plugins {{
    id 'java'
}}

java {{
    toolchain {{
        languageVersion = JavaLanguageVersion.of(17)
    }}
}}

repositories {{
    mavenCentral()
}}

dependencies {{
{lines}
{"    testRuntimeOnly 'org.junit.platform:junit-platform-launcher'" if junit else ""}
}}

test {{
    {"useJUnitPlatform()" if junit else "useTestNG()"}
    testLogging {{ events 'passed', 'failed', 'skipped' }}
}}
"""


def scaffold(profile: dict, project_name: str = "specpilot-tests") -> list[GenFile]:
    """All files for a new framework, plus the login helper and the standards guide."""
    from .auth import auth_files
    from .standards import standards_file

    return _scaffold(profile, project_name) + auth_files(profile) + [standards_file(profile)]


def _scaffold(profile: dict, project_name: str) -> list[GenFile]:
    tool, lang = profile.get("tool") or "", profile.get("language") or ""
    build, runner, api = profile.get("build_tool", ""), profile.get("runner", ""), profile.get("api_library", "")
    name = project_name.lower().replace(" ", "-")
    files: list[GenFile] = []
    env_example = """# Copy to .env and fill in. Never commit real values.
BASE_URL=https://test.example.com
SP_USERNAME=
SP_PASSWORD=
# Sandbox payment card for full journeys. Test cards only, for example 4242424242424242.
SP_CARD_NUMBER=
SP_CARD_EXPIRY=
SP_CARD_CVV=
SP_CARD_NAME=
# OTP: manual | totp | mailbox
SP_OTP_METHOD=manual
SP_TOTP_SECRET=
SP_MAILBOX_API_URL=
SP_MAILBOX_TOKEN=
SP_OTP_WAIT_SECONDS=120
# Set by AutoQA Studio during runs so manual OTP prompts reach the app
SPECPILOT_URL=
SPECPILOT_RUN_TOKEN=
"""
    files.append(GenFile(".env.example", env_example))
    files.append(GenFile(".gitignore", "node_modules/\ntarget/\nbuild/\n.gradle/\n__pycache__/\n.venv/\n.env\ntest-results/\nplaywright-report/\ncypress/videos/\ncypress/screenshots/\nallure-results/\n"))
    ts = lang == "typescript"
    if lang in ("typescript", "javascript"):
        x = "ts" if ts else "js"
        run = {"npm": "npm run", "yarn": "yarn", "pnpm": "pnpm"}.get(build, "npm run")
        files.append(GenFile(f"src/support/otp.{x}", OTP_TS if ts else _strip_ts(OTP_TS)))
        files.append(GenFile(f"src/support/credentials.{x}", CREDS_TS if ts else _strip_ts(CREDS_TS)))
        if ts:
            files.append(GenFile("tsconfig.json", '{\n  "compilerOptions": {\n    "target": "ES2022",\n    "module": "commonjs",\n    "moduleResolution": "node",\n    "strict": true,\n    "esModuleInterop": true,\n    "skipLibCheck": true,\n    "types": ["node"' + (', "cypress"' if tool == "cypress" else (', "jest"' if runner == "jest" else (', "mocha"' if runner == "mocha" else ""))) + ']\n  },\n  "include": ["src", "tests", "cypress", "*.ts"]\n}\n'))
        if tool == "playwright":
            files.append(GenFile("package.json", _pkg_json(name, {"test": "playwright test", "test:headed": "playwright test --headed", "report": "playwright show-report"}, {"@playwright/test": V["playwright_npm"]}, ts)))
            files.append(GenFile(f"playwright.config.{x}", ("import { defineConfig, devices } from '@playwright/test';\n\nexport default defineConfig({" if ts else "const { defineConfig, devices } = require('@playwright/test');\n\nmodule.exports = defineConfig({") + """
  testDir: './tests',
  timeout: 60_000,
  retries: 0,
  reporter: [['list'], ['junit', { outputFile: 'test-results/junit.xml' }], ['html', { open: 'never' }]],
  use: {
    baseURL: process.env.BASE_URL,
    launchOptions: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH } : {},
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
});
"""))
            base = ("import { Page, Locator } from '@playwright/test';\nimport { loginIfNeeded } from '../support/auth';\n\nexport class BasePage {\n  constructor(readonly page: Page) {}\n" if ts else "const { loginIfNeeded } = require('../support/auth');\n\nclass BasePage {\n  constructor(page) {\n    this.page = page;\n  }\n") + """
  /**
   * Opens a path. Signs in first when the app shows the login form.
   * Screens that need app state (for example items in a cart) replay the setup steps
   * that exploration recorded. A step whose element is not there is skipped.
   */
  async goto(path""" + (": string, setup: [string, string][] = []" if ts else ", setup = []") + """) {
    await this.page.goto(path);
    if (await loginIfNeeded(this.page)) await this.page.goto(path);
    if (setup.length) {
      for (const [stepPath, css] of setup) {
        await this.page.goto(stepPath);
        await this.page.waitForLoadState('networkidle').catch(() => {});
        if ((await this.page.locator(css).count()) === 0) continue;
        await this.page.locator(css).first().click();
        await this.page.waitForLoadState('networkidle').catch(() => {});
      }
      await this.page.goto(path);
    }
    // Wait for the page scripts to finish loading so buttons have their handlers.
    await this.page.waitForLoadState('networkidle').catch(() => {});
    if (!this.isOn(path)) {
      throw new Error(`Precondition not met: opening ${path} landed on ${this.page.url()}. This screen needs app state, for example items in a cart.`);
    }
  }

  isOn(path""" + (": string" if ts else "") + """) {
    const want = new URL(path, 'http://x').pathname.replace(/\\/$/, '');
    const got = new URL(this.page.url()).pathname.replace(/\\/$/, '');
    return want === '' || got === want;
  }

  async waitForReady() {
    await this.page.waitForLoadState('domcontentloaded');
  }

  errorMessages() {
    return this.page.locator('[role=alert], .error, .invalid-feedback, .field-error');
  }
}
""" + ("" if ts else "\nmodule.exports = { BasePage };\n")
            files.append(GenFile(f"{page_dir(profile)}/BasePage.{x}", base))
        elif tool == "cypress":
            files.append(GenFile("package.json", _pkg_json(name, {"test": "cypress run", "open": "cypress open"}, {"cypress": V["cypress"]}, ts)))
            files.append(GenFile(f"cypress.config.{x}", ("import { defineConfig } from 'cypress';\n\nexport default defineConfig({" if ts else "const { defineConfig } = require('cypress');\n\nmodule.exports = defineConfig({") + """
  reporter: 'junit',
  reporterOptions: { mochaFile: 'test-results/junit-[hash].xml' },
  e2e: {
    baseUrl: process.env.BASE_URL,
    supportFile: 'cypress/support/e2e.""" + x + """',
    specPattern: 'cypress/e2e/**/*.cy.{js,ts}',
    setupNodeEvents(on) {
      on('task', {
        async otp(site""" + (": string" if ts else "") + """) {
          const { otpProvider } = require('./src/support/otp');
          return otpProvider().getOtp(site);
        },
      });
    },
  },
  env: {
    SP_USERNAME: process.env.SP_USERNAME,
    SP_PASSWORD: process.env.SP_PASSWORD,
    SP_CARD_NUMBER: process.env.SP_CARD_NUMBER,
    SP_CARD_EXPIRY: process.env.SP_CARD_EXPIRY,
    SP_CARD_CVV: process.env.SP_CARD_CVV,
    SP_CARD_NAME: process.env.SP_CARD_NAME,
  },
});
"""))
            files.append(GenFile(f"cypress/support/e2e.{x}", "// Global hooks. Credentials come from Cypress.env, filled from environment variables.\n" + ("import './login';\n" if ts else "require('./login');\n") + "\nCypress.on('uncaught:exception', () => true);\n"))
        else:  # selenium js/ts, or API-only js/ts when tool is empty
            deps = {"selenium-webdriver": V["selenium_js"]} if tool == "selenium" else {}
            if runner == "jest":
                deps.update({"jest": V["jest"]})
                if ts:
                    deps.update({"ts-jest": V["tsjest"], "@types/jest": "^29.5.14", "@types/selenium-webdriver": "^4.1.27"})
                scripts = {"test": "jest --runInBand"}
                files.append(GenFile("jest.config.js", "module.exports = {\n  " + ("preset: 'ts-jest',\n  " if ts else "") + "testEnvironment: 'node',\n  testTimeout: 120000,\n  reporters: ['default', ['jest-junit', { outputDirectory: 'test-results', outputName: 'junit.xml' }]],\n};\n"))
                deps["jest-junit"] = "^16.0.0"
            else:
                deps.update({"mocha": V["mocha"], "mocha-junit-reporter": "^2.2.1"})
                if ts:
                    deps.update({"ts-node": V["tsnode"], "@types/mocha": "^10.0.10", "@types/selenium-webdriver": "^4.1.27"})
                scripts = {"test": "mocha --reporter mocha-junit-reporter --reporter-options mochaFile=test-results/junit.xml" + (" -r ts-node/register 'tests/**/*.spec.ts'" if ts else " 'tests/**/*.spec.js'") + " --recursive"}
            if api in ("axios", "supertest"):
                deps[api] = V[api]
            if not tool:
                deps.pop("@types/selenium-webdriver", None)
                files.append(GenFile("package.json", _pkg_json(name, scripts, deps, ts)))
                files.append(GenFile("README.md", f"# {project_name}\n\nGenerated by AutoQA Studio (API tests with {lang}).\n\n1. Copy `api.env.example` to `.env` and fill in values from your secret store.\n2. Install: `{build or 'npm'} install`\n3. Run: `{run} test`\n"))
                return files
            files.append(GenFile("package.json", _pkg_json(name, scripts, deps, ts)))
            files.append(GenFile(f"src/support/driver.{x}", ("import { Builder, WebDriver } from 'selenium-webdriver';\nimport chrome from 'selenium-webdriver/chrome';\n\nexport async function createDriver(): Promise<WebDriver> {" if ts else "const { Builder } = require('selenium-webdriver');\nconst chrome = require('selenium-webdriver/chrome');\n\nasync function createDriver() {") + """
  const options = new chrome.Options();
  if (process.env.HEADLESS !== '0') options.addArguments('--headless=new');
  options.addArguments('--window-size=1366,900');
  // Password manager off: its bubble after a sign-in can take the mouse, so clicks do nothing.
  options.setUserPreferences({ credentials_enable_service: false, 'profile.password_manager_enabled': false, 'profile.password_manager_leak_detection': false });
  return new Builder().forBrowser('chrome').setChromeOptions(options).build();
}
""" + ("" if ts else "\nmodule.exports = { createDriver };\n")))
            files.append(GenFile(f"{page_dir(profile)}/BasePage.{x}", ("import { By, until, WebDriver, WebElement } from 'selenium-webdriver';\nimport { loginIfNeeded } from '../support/auth';\n\nexport class BasePage {\n  constructor(protected driver: WebDriver) {}\n\n  get baseUrl(): string {\n    return process.env.BASE_URL ?? '';\n  }\n\n  /** Opens a path. Signs in first when the app shows the login form. Replays the setup steps recorded for screens that need app state. */\n  async goto(path: string, setup: [string, string][] = []): Promise<void> {\n    await this.driver.get(this.baseUrl + path);\n    if (await loginIfNeeded(this.driver)) await this.driver.get(this.baseUrl + path);\n    if (setup.length) {\n      for (const [stepPath, css] of setup) {\n        await this.driver.get(this.baseUrl + stepPath);\n        if ((await this.driver.findElements(By.css(css))).length === 0) continue;\n        await this.click(By.css(css));\n      }\n      await this.driver.get(this.baseUrl + path);\n    }\n    if (!(await this.isOn(path))) {\n      throw new Error(`Precondition not met: opening ${path} landed on ${await this.driver.getCurrentUrl()}. This screen needs app state, for example items in a cart.`);\n    }\n  }\n\n  async isOn(path: string): Promise<boolean> {\n    const want = new URL(path, 'http://x').pathname.replace(/\\/$/, '');\n    const got = new URL(await this.driver.getCurrentUrl()).pathname.replace(/\\/$/, '');\n    return want === '' || got === want;\n  }\n\n  async find(by: By): Promise<WebElement> {" if ts else "const { By, until } = require('selenium-webdriver');\nconst { loginIfNeeded } = require('../support/auth');\n\nclass BasePage {\n  constructor(driver) {\n    this.driver = driver;\n  }\n\n  get baseUrl() {\n    return process.env.BASE_URL || '';\n  }\n\n  /** Opens a path. Signs in first when the app shows the login form. Replays the setup steps recorded for screens that need app state. */\n  async goto(path, setup = []) {\n    await this.driver.get(this.baseUrl + path);\n    if (await loginIfNeeded(this.driver)) await this.driver.get(this.baseUrl + path);\n    if (setup.length) {\n      for (const [stepPath, css] of setup) {\n        await this.driver.get(this.baseUrl + stepPath);\n        if ((await this.driver.findElements(By.css(css))).length === 0) continue;\n        await this.click(By.css(css));\n      }\n      await this.driver.get(this.baseUrl + path);\n    }\n    if (!(await this.isOn(path))) {\n      throw new Error(`Precondition not met: opening ${path} landed on ${await this.driver.getCurrentUrl()}. This screen needs app state, for example items in a cart.`);\n    }\n  }\n\n  async isOn(path) {\n    const want = new URL(path, 'http://x').pathname.replace(/\\/$/, '');\n    const got = new URL(await this.driver.getCurrentUrl()).pathname.replace(/\\/$/, '');\n    return want === '' || got === want;\n  }\n\n  async find(by) {") + """
    return this.driver.wait(until.elementLocated(by), 15000);
  }

  async type(by""" + (": By, value: string" if ts else ", value") + """) {
    const el = await this.find(by);
    await el.clear();
    await el.sendKeys(value);
  }

  async click(by""" + (": By" if ts else "") + """) {
    const el = await this.find(by);
    await this.driver.wait(until.elementIsEnabled(el), 15000);
    await el.click();
  }

  async isVisible(by""" + (": By" if ts else "") + """) {
    const els = await this.driver.findElements(by);
    for (const e of els) if (await e.isDisplayed()) return true;
    return false;
  }
}
""" + ("" if ts else "\nmodule.exports = { BasePage };\n")))
        files.append(GenFile("README.md", f"# {project_name}\n\nGenerated by AutoQA Studio ({tool or 'API'} with {lang}).\n\n1. Copy `.env.example` to `.env` and fill in values from your secret store.\n2. Install: `{build or 'npm'} install`\n3. Run: `{run} test`\n"))
    elif lang == "python":
        reqs = ["pytest>=8.3", "pytest-xdist>=3.6", "pyotp>=2.9", "requests>=2.32", "python-dotenv>=1.0"]
        if tool == "playwright":
            reqs += [f"playwright>={V['playwright_py']}", "pytest-playwright>=0.6"]
        if tool == "selenium":
            reqs += [f"selenium>={V['selenium_py']}"]
        if api == "httpx":
            reqs.append("httpx>=0.28")
        if build == "poetry":
            dep_lines = "\n".join(f'{r.split(">=")[0]} = ">={r.split(">=")[1]}"' for r in reqs)
            files.append(GenFile("pyproject.toml", f'[tool.poetry]\nname = "{name}"\nversion = "1.0.0"\ndescription = "Generated by AutoQA Studio"\nauthors = []\npackage-mode = false\n\n[tool.poetry.dependencies]\npython = "^3.10"\n{dep_lines}\n\n[build-system]\nrequires = ["poetry-core"]\nbuild-backend = "poetry.core.masonry.api"\n'))
        else:
            files.append(GenFile("requirements.txt", "\n".join(reqs) + "\n"))
        files.append(GenFile("pytest.ini", "[pytest]\ntestpaths = tests\n# -n 4 runs four tests at a time (pytest-xdist). Use -n 0 to run one by one while debugging.\naddopts = -ra -n 4 --junitxml=test-results/junit.xml\npythonpath = .\n"))
        files.append(GenFile("support/__init__.py", ""))
        files.append(GenFile("support/otp.py", OTP_PY))
        files.append(GenFile("pages/__init__.py", ""))
        files.append(GenFile("tests/__init__.py", ""))
        if tool == "playwright":
            files.append(GenFile("conftest.py", '"""Shared fixtures. BASE_URL comes from the environment."""\n\nimport os\n\nimport pytest\nfrom dotenv import load_dotenv\n\nload_dotenv()\n\n\n@pytest.fixture(scope="session")\ndef base_url() -> str:\n    return os.environ.get("BASE_URL", "")\n\n\n@pytest.fixture(scope="session")\ndef browser_context_args(browser_context_args):\n    return {**browser_context_args, "base_url": os.environ.get("BASE_URL", ""), "ignore_https_errors": True}\n\n\n@pytest.fixture(scope="session")\ndef browser_type_launch_args(browser_type_launch_args):\n    exe = os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH")\n    return {**browser_type_launch_args, **({"executable_path": exe} if exe else {})}\n'))
            files.append(GenFile("pages/base_page.py", 'from urllib.parse import urlparse\n\nfrom playwright.sync_api import Locator, Page\n\nfrom support.auth import login_if_needed\n\n\nclass BasePage:\n    def __init__(self, page: Page) -> None:\n        self.page = page\n\n    def goto(self, path: str, setup: list | tuple = ()) -> None:\n        """Open a path. Sign in first when the app shows the login form.\n\n        Screens that need app state (for example items in a cart) replay the setup steps\n        that exploration recorded. A step whose element is not there is skipped.\n        """\n        self.page.goto(path)\n        if login_if_needed(self.page):\n            self.page.goto(path)\n        if setup:\n            for step_path, css in setup:\n                self.page.goto(step_path)\n                self.page.wait_for_load_state("networkidle")\n                if self.page.locator(css).count() == 0:\n                    continue\n                self.page.locator(css).first.click()\n                self.page.wait_for_load_state("networkidle")\n            self.page.goto(path)\n        # Wait for the page scripts to finish loading so buttons have their handlers.\n        try:\n            self.page.wait_for_load_state("networkidle")\n        except Exception:  # noqa: BLE001 - busy pages never go idle\n            pass\n        if not self.is_on(path):\n            raise AssertionError(f"Precondition not met: opening {path} landed on {self.page.url}. This screen needs app state, for example items in a cart.")\n\n    def is_on(self, path: str) -> bool:\n        want = urlparse(path).path.rstrip("/")\n        return want == "" or urlparse(self.page.url).path.rstrip("/") == want\n\n    def error_messages(self) -> Locator:\n        return self.page.locator("[role=alert], .error, .invalid-feedback, .field-error")\n'))
        elif tool == "selenium":
            files.append(GenFile("conftest.py", '"""Shared fixtures. BASE_URL comes from the environment."""\n\nimport os\n\nimport pytest\nfrom dotenv import load_dotenv\nfrom selenium import webdriver\n\nload_dotenv()\n\n\n@pytest.fixture(scope="session")\ndef base_url() -> str:\n    return os.environ.get("BASE_URL", "")\n\n\n@pytest.fixture\ndef driver():\n    options = webdriver.ChromeOptions()\n    if os.environ.get("HEADLESS", "1") != "0":\n        options.add_argument("--headless=new")\n    options.add_argument("--window-size=1366,900")\n    # Password manager off: its bubble after a sign-in can take the mouse, so clicks do nothing.\n    options.add_experimental_option("prefs", {"credentials_enable_service": False, "profile.password_manager_enabled": False, "profile.password_manager_leak_detection": False})\n    d = webdriver.Chrome(options=options)\n    yield d\n    d.quit()\n'))
            files.append(GenFile("pages/base_page.py", 'from urllib.parse import urlparse\n\nfrom selenium.webdriver.remote.webdriver import WebDriver\nfrom selenium.webdriver.remote.webelement import WebElement\nfrom selenium.webdriver.support import expected_conditions as EC\nfrom selenium.webdriver.support.ui import WebDriverWait\n\nfrom support.auth import login_if_needed\n\n\nclass BasePage:\n    def __init__(self, driver: WebDriver, base_url: str = "") -> None:\n        self.driver = driver\n        self.base_url = base_url\n        self.wait = WebDriverWait(driver, 15)\n\n    def goto(self, path: str, setup: list | tuple = ()) -> None:\n        """Open a path. Sign in first when the app shows the login form. Replay the setup steps recorded for screens that need app state."""\n        self.driver.get(self.base_url + path)\n        if login_if_needed(self.driver):\n            self.driver.get(self.base_url + path)\n        if setup:\n            for step_path, css in setup:\n                self.driver.get(self.base_url + step_path)\n                if not self.driver.find_elements("css selector", css):\n                    continue\n                self.click(("css selector", css))\n            self.driver.get(self.base_url + path)\n        if not self.is_on(path):\n            raise AssertionError(f"Precondition not met: opening {path} landed on {self.driver.current_url}. This screen needs app state, for example items in a cart.")\n\n    def is_on(self, path: str) -> bool:\n        want = urlparse(path).path.rstrip("/")\n        return want == "" or urlparse(self.driver.current_url).path.rstrip("/") == want\n\n    def find(self, locator) -> WebElement:\n        return self.wait.until(EC.presence_of_element_located(locator))\n\n    def type(self, locator, value: str) -> None:\n        el = self.find(locator)\n        el.clear()\n        el.send_keys(value)\n\n    def click(self, locator) -> None:\n        self.wait.until(EC.element_to_be_clickable(locator)).click()\n\n    def is_visible(self, locator) -> bool:\n        return any(e.is_displayed() for e in self.driver.find_elements(*locator))\n'))
        else:
            files.append(GenFile("conftest.py", '"""Shared fixtures for API tests."""\n\nimport os\n\nimport pytest\nfrom dotenv import load_dotenv\n\nload_dotenv()\n\n\n@pytest.fixture(scope="session")\ndef base_url() -> str:\n    return os.environ.get("BASE_URL", "")\n'))
        install = "poetry install" if build == "poetry" else "pip install -r requirements.txt" + (" && playwright install chromium" if tool == "playwright" else "")
        files.append(GenFile("README.md", f"# {project_name}\n\nGenerated by AutoQA Studio ({tool or 'API'} with Python).\n\n1. Copy `.env.example` to `.env` and fill in values from your secret store.\n2. Install: `{install}`\n3. Run: `pytest`\n"))
    elif lang == "java":
        pkg = java_pkg(profile)
        junit = runner == "junit5"
        deps: list[tuple[str, str, str]] = []
        if tool == "playwright":
            deps.append(("com.microsoft.playwright", "playwright", V["playwright_java"]))
        if tool == "selenium":
            deps.append(("org.seleniumhq.selenium", "selenium-java", V["selenium_java"]))
        deps.append(("org.junit.jupiter", "junit-jupiter", V["junit"]) if junit else ("org.testng", "testng", V["testng"]))
        if api == "rest-assured":
            deps.append(("io.rest-assured", "rest-assured", V["restassured"]))
        deps.append(("com.fasterxml.jackson.core", "jackson-databind", V["jackson"]))
        if build == "gradle":
            files.append(GenFile("build.gradle", _gradle(deps, junit)))
            files.append(GenFile("settings.gradle", f"rootProject.name = '{name}'\n"))
        else:
            files.append(GenFile("pom.xml", _pom(pkg, deps, name)))
        files.extend(_otp_java(pkg))
        bt = java_dir(profile, "base")
        before = "@BeforeEach" if junit else "@BeforeMethod"
        after = "@AfterEach" if junit else "@AfterMethod(alwaysRun = true)"
        imports = "import org.junit.jupiter.api.AfterEach;\nimport org.junit.jupiter.api.BeforeEach;" if junit else "import org.testng.annotations.AfterMethod;\nimport org.testng.annotations.BeforeMethod;"
        if tool == "playwright":
            files.append(GenFile(f"{bt}/BaseTest.java", f"""package {pkg}.base;

import com.microsoft.playwright.*;
{imports}

/** Starts one browser context per test. BASE_URL comes from the environment. */
public abstract class BaseTest {{
    protected Playwright playwright;
    protected Browser browser;
    protected BrowserContext context;
    protected Page page;

    {before}
    public void setUp() {{
        playwright = Playwright.create();
        BrowserType.LaunchOptions opts = new BrowserType.LaunchOptions().setHeadless(!"0".equals(System.getenv("HEADLESS")));
        String exe = System.getenv("PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH");
        if (exe != null && !exe.isEmpty()) opts.setExecutablePath(java.nio.file.Paths.get(exe));
        browser = playwright.chromium().launch(opts);
        context = browser.newContext(new Browser.NewContextOptions().setBaseURL(System.getenv().getOrDefault("BASE_URL", "")));
        page = context.newPage();
    }}

    {after}
    public void tearDown() {{
        if (context != null) context.close();
        if (browser != null) browser.close();
        if (playwright != null) playwright.close();
    }}
}}
""", "support"))
            files.append(GenFile(f"{page_dir(profile)}/BasePage.java", f"""package {pkg}.pages;

import com.microsoft.playwright.Locator;
import com.microsoft.playwright.Page;
import {pkg}.support.Login;

public abstract class BasePage {{
    protected final Page page;

    protected BasePage(Page page) {{
        this.page = page;
    }}

    protected String baseUrl() {{
        return System.getenv().getOrDefault("BASE_URL", "");
    }}

    /** Opens a path. Signs in first when the app shows the login form. */
    protected void goTo(String path) {{
        goTo(path, new String[0][]);
    }}

    /** Opens a path. Replays the setup steps recorded for screens that need app state (for example items in a cart). */
    protected void goTo(String path, String[][] setup) {{
        page.navigate(baseUrl() + path);
        if (Login.ifNeeded(page)) page.navigate(baseUrl() + path);
        if (setup.length > 0) {{
            for (String[] step : setup) {{
                page.navigate(baseUrl() + step[0]);
                page.waitForLoadState(com.microsoft.playwright.options.LoadState.NETWORKIDLE);
                if (page.locator(step[1]).count() == 0) continue;
                page.locator(step[1]).first().click();
                page.waitForLoadState(com.microsoft.playwright.options.LoadState.NETWORKIDLE);
            }}
            page.navigate(baseUrl() + path);
        }}
        // Wait for the page scripts to finish loading so buttons have their handlers.
        page.waitForLoadState(com.microsoft.playwright.options.LoadState.NETWORKIDLE);
        if (!isOn(path)) {{
            throw new AssertionError("Precondition not met: opening " + path + " landed on " + page.url() + ". This screen needs app state, for example items in a cart.");
        }}
    }}

    protected boolean isOn(String path) {{
        String want = java.net.URI.create("http://x" + (path.startsWith("/") ? path : "/" + path)).getPath().replaceAll("/$", "");
        String got = java.net.URI.create(page.url()).getPath().replaceAll("/$", "");
        return want.isEmpty() || got.equals(want);
    }}

    public Locator errorMessages() {{
        return page.locator("[role=alert], .error, .invalid-feedback, .field-error");
    }}
}}
"""))
        elif tool == "selenium":
            files.append(GenFile(f"{bt}/BaseTest.java", f"""package {pkg}.base;

import org.openqa.selenium.WebDriver;
import org.openqa.selenium.chrome.ChromeDriver;
import org.openqa.selenium.chrome.ChromeOptions;
{imports}

/** One browser per test. Selenium Manager resolves the driver. */
public abstract class BaseTest {{
    protected WebDriver driver;

    {before}
    public void setUp() {{
        ChromeOptions options = new ChromeOptions();
        if (!"0".equals(System.getenv("HEADLESS"))) options.addArguments("--headless=new");
        options.addArguments("--window-size=1366,900");
        // Password manager off: its bubble after a sign-in can take the mouse, so clicks do nothing.
        options.setExperimentalOption("prefs", java.util.Map.of("credentials_enable_service", false, "profile.password_manager_enabled", false, "profile.password_manager_leak_detection", false));
        driver = new ChromeDriver(options);
    }}

    {after}
    public void tearDown() {{
        if (driver != null) driver.quit();
    }}
}}
"""))
            files.append(GenFile(f"{page_dir(profile)}/BasePage.java", f"""package {pkg}.pages;

import java.time.Duration;
import org.openqa.selenium.By;
import org.openqa.selenium.WebDriver;
import org.openqa.selenium.WebElement;
import org.openqa.selenium.support.ui.ExpectedConditions;
import org.openqa.selenium.support.ui.WebDriverWait;
import {pkg}.support.Login;

public abstract class BasePage {{
    protected final WebDriver driver;
    protected final WebDriverWait wait;

    protected BasePage(WebDriver driver) {{
        this.driver = driver;
        this.wait = new WebDriverWait(driver, Duration.ofSeconds(15));
    }}

    protected String baseUrl() {{
        return System.getenv().getOrDefault("BASE_URL", "");
    }}

    /** Opens a path. Signs in first when the app shows the login form. */
    protected void goTo(String path) {{
        goTo(path, new String[0][]);
    }}

    /** Opens a path. Replays the setup steps recorded for screens that need app state (for example items in a cart). */
    protected void goTo(String path, String[][] setup) {{
        driver.get(baseUrl() + path);
        if (Login.ifNeeded(driver)) driver.get(baseUrl() + path);
        if (setup.length > 0) {{
            for (String[] step : setup) {{
                driver.get(baseUrl() + step[0]);
                if (driver.findElements(By.cssSelector(step[1])).isEmpty()) continue;
                click(By.cssSelector(step[1]));
            }}
            driver.get(baseUrl() + path);
        }}
        if (!isOn(path)) {{
            throw new AssertionError("Precondition not met: opening " + path + " landed on " + driver.getCurrentUrl() + ". This screen needs app state, for example items in a cart.");
        }}
    }}

    protected boolean isOn(String path) {{
        String want = java.net.URI.create("http://x" + (path.startsWith("/") ? path : "/" + path)).getPath().replaceAll("/$", "");
        String got = java.net.URI.create(driver.getCurrentUrl()).getPath().replaceAll("/$", "");
        return want.isEmpty() || got.equals(want);
    }}

    protected WebElement find(By by) {{
        return wait.until(ExpectedConditions.presenceOfElementLocated(by));
    }}

    protected void type(By by, String value) {{
        WebElement el = find(by);
        el.clear();
        el.sendKeys(value);
    }}

    protected void type(WebElement el, String value) {{
        wait.until(ExpectedConditions.visibilityOf(el));
        el.clear();
        el.sendKeys(value);
    }}

    protected void click(By by) {{
        wait.until(ExpectedConditions.elementToBeClickable(by)).click();
    }}

    protected void click(WebElement el) {{
        wait.until(ExpectedConditions.elementToBeClickable(el)).click();
    }}

    public boolean isVisible(By by) {{
        return driver.findElements(by).stream().anyMatch(WebElement::isDisplayed);
    }}
}}
"""))
        else:
            files.append(GenFile(f"{bt}/BaseTest.java", f"package {pkg}.base;\n\n/** Base for API tests. BASE_URL comes from the environment. */\npublic abstract class BaseTest {{\n    protected String baseUrl() {{\n        return System.getenv().getOrDefault(\"BASE_URL\", \"\");\n    }}\n}}\n"))
        run = "gradle test" if build == "gradle" else "mvn test"
        files.append(GenFile("README.md", f"# {project_name}\n\nGenerated by AutoQA Studio ({tool or 'API'} with Java, {runner}).\n\n1. Export the variables in `.env.example` from your secret store.\n2. Run: `{run}`\n"))
    return files


def _strip_ts(code: str) -> str:
    """Turn the small TypeScript support files into CommonJS JavaScript."""
    import re

    out = code
    out = re.sub(r"export interface \w+ \{[\s\S]*?\n\}\n\n", "", out)
    out = re.sub(r" implements \w+", "", out)
    out = re.sub(r"\((\w+): string(?:, (\w+) = (\d+), (\w+) = (\d+), (\w+) = Date\.now\(\))?\)", lambda m: "(" + ", ".join(x for x in [m.group(1), m.group(2) and f"{m.group(2)} = {m.group(3)}", m.group(4) and f"{m.group(4)} = {m.group(5)}", m.group(6) and f"{m.group(6)} = Date.now()"] if x) + ")", out)
    out = re.sub(r"\): Promise<\w+> \{", ") {", out)
    out = re.sub(r"\): (string|Buffer|OtpProvider) \{", ") {", out)
    out = re.sub(r"\(ms: number\)", "(ms)", out)
    out = re.sub(r" as \{[^}]*\}", "", out)
    out = re.sub(r"const bytes = \[\];", "const bytes = [];", out)
    out = out.replace("import { createHmac } from 'node:crypto';", "const { createHmac } = require('node:crypto');")
    names = re.findall(r"export (?:class|function|const) (\w+)", out)
    out = re.sub(r"export (class|function|const) ", r"\1 ", out)
    return out + f"\nmodule.exports = {{ {', '.join(names)} }};\n"
