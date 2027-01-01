"""The execution report a person reviews before the push.

One self-contained HTML page. For every test case it shows the steps (the locator variable, the action and the
value), the checks, the logs and a screenshot of the last page.
"""

from __future__ import annotations

import base64
import html
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..agents import automation
from ..agents.defects import case_key
from ..agents.triage import LABELS
from ..config import settings
from ..models import Environment, Project, Result, Run, Script, TestCase

CSS = """.case{border:1px solid #d8dfe8;border-left-width:5px;border-radius:8px;margin:10px 0;break-inside:avoid-page}.case>summary{cursor:pointer;padding:10px 14px;display:flex;gap:10px;align-items:baseline;flex-wrap:wrap}
.case .in{padding:0 14px 14px}.case h4{margin:14px 0 4px;color:#1f3a5f}.passed{border-left-color:#1b7f4b}.failed{border-left-color:#b42318}.flaky{border-left-color:#a15c00}.other{border-left-color:#8793a5}
.st{font-weight:600;text-transform:capitalize}.st.passed{color:#1b7f4b}.st.failed{color:#b42318}.st.flaky{color:#a15c00}.case code{font-family:ui-monospace,Consolas,monospace;overflow-wrap:anywhere}
.case pre{background:#f5f7fa;border:1px solid #e3e8ef;border-radius:6px;padding:8px;font-size:11px;white-space:pre-wrap;overflow-wrap:anywhere;max-height:320px;overflow:auto}
.case img{max-width:100%;border:1px solid #d8dfe8;border-radius:6px}tr.bad td{background:#fdecea}.verdict{border-radius:8px;padding:12px 16px;margin:12px 0}.verdict.ok{background:#e7f5ee}.verdict.no{background:#fff4e0}
.filters{margin:14px 0;display:flex;gap:8px;flex-wrap:wrap}.filters button{font:inherit;padding:6px 12px;border:1px solid #b9c4d2;border-radius:16px;background:#fff;color:#1d2433;cursor:pointer}.filters button[aria-pressed=true]{background:#1f3a5f;color:#fff}
.case[hidden]{display:none}@media print{.filters{display:none}.case pre{max-height:none}}"""

JS = """document.querySelectorAll('.filters button').forEach(function(b){b.addEventListener('click',function(){
document.querySelectorAll('.filters button').forEach(function(x){x.setAttribute('aria-pressed',String(x===b))});
document.querySelectorAll('.case').forEach(function(c){c.hidden=b.dataset.show!=='all'&&c.dataset.group!==b.dataset.show})})});"""

STATUS = {"product_defect": "failed", "not_verified": "not verified", "needs_human": "failed"}


def _e(value) -> str:
    return html.escape(str(value if value is not None else ""))


def group_of(r: Result) -> str:
    if r.status in ("passed", "failed", "flaky"):
        return r.status
    return "failed" if r.status in ("needs_human", "product_defect", "error") else "other"


def screenshot(project_id: int, res: Result) -> Path | None:
    base = (settings.data_dir / "artifacts" / f"project-{project_id}").resolve()
    file = (base / res.screenshot).resolve() if res.screenshot else None
    return file if file and file.is_relative_to(base) and file.is_file() else None


def case_html(project_id: int, r: Result, case: TestCase | None, opened: bool) -> str:
    group = group_of(r)
    title = f"{case.key} {case.title}" if case else r.test_name
    out = [f"<details class='case {group}' data-group='{group}'{' open' if opened else ''}><summary><span class='st {group}'>{_e(STATUS.get(r.status, r.status.replace('_', ' ')))}</span><b>{_e(title)}</b><span class='muted'>{_e(f'{len(r.steps)} steps' if r.steps else '')}</span></summary><div class='in'>"]
    if r.classification or r.reason:
        out.append(f"<p><b>{_e(LABELS.get(r.classification, r.classification) or 'Reason')}:</b> {_e(r.reason)}</p>")
    if r.fix_note:
        out.append(f"<p><b>Fix:</b> {_e(r.fix_note)}</p>")
    if case:
        out.append(f"<p class='muted'>Expected result: {_e(case.expected)}</p>")
    attempts = [a.get("status", "") for a in r.attempts or []]
    if len(attempts) > 1:
        out.append(f"<p class='muted'>Attempts: {_e(', '.join(attempts))}</p>")
    if r.steps:
        rows = "".join(
            f"<tr{' class=bad' if s.get('result') == 'failed' else ''}><td>{i}</td><td>{_e(s.get('at'))} s</td><td><code>{_e(s.get('element'))}</code></td><td>{_e(s.get('label'))}{'<br>' if s.get('label') and s.get('locator') else ''}<span class='muted'><code>{_e(s.get('locator'))}</code></span></td>"
            f"<td>{_e(s.get('action'))}</td><td>{_e(s.get('value'))}</td><td>{_e(s.get('result'))}</td></tr>" for i, s in enumerate(r.steps, 1))
        out.append(f"<h4>Steps</h4><table><thead><tr><th>No.</th><th>Time</th><th>Locator variable</th><th>Field and locator</th><th>Action</th><th>Value or check</th><th>Result</th></tr></thead><tbody>{rows}</tbody></table>")
    elif r.status == "skipped":
        out.append("<p class='muted'>The test was skipped, so it has no steps.</p>")
    else:
        out.append("<p class='muted'>No steps were recorded. API tests have no screen, and a test that stops before its first step has nothing to record.</p>")
    if r.message:
        out.append(f"<h4>Error</h4><pre>{_e(r.message[:6000])}</pre>")
    if r.steps or r.logs:
        out.append(f"<h4>Logs</h4><pre>{_e(r.logs or 'The browser wrote no messages during this test.')}</pre>")
    shot = screenshot(project_id, r)
    if shot:
        out.append(f"<h4>Last page</h4><p class='muted'>{_e(r.page_url)}</p><img alt='Last page of {_e(title)}' src='data:image/png;base64,{base64.b64encode(shot.read_bytes()).decode()}'>")
    out.append("</div></details>")
    return "".join(out)


def cases_section(db: Session, project: Project, run: Run, opened: bool = False) -> str:
    cases = {c.key: c for c in db.scalars(select(TestCase).where(TestCase.project_id == project.id))}
    results = list(db.scalars(select(Result).where(Result.run_id == run.id)))
    order = {"failed": 0, "flaky": 1, "passed": 2, "other": 3}
    results.sort(key=lambda r: (order[group_of(r)], case_key(r.test_name) or r.test_name))
    return "".join(case_html(project.id, r, cases.get(case_key(r.test_name)), opened or group_of(r) in ("failed", "flaky")) for r in results)


def build(db: Session, project: Project, run: Run, opened: bool = False) -> str:
    from .reports import CSS as BASE

    s = run.summary or {}
    cfg = automation.config(project)
    env = db.get(Environment, run.environment_id) if run.environment_id else None
    out = [f"<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>Execution report: {_e(project.name)}, run {run.id}</title><style>{BASE}{CSS}</style></head><body>"]
    where = [f"Run {run.id}", str(run.finished_at or run.created_at)[:16] + " UTC"] + ([f"Environment: {env.name}"] if env else []) + ([f"Branch: {cfg['branch']}"] if cfg.get("branch_ready") and cfg.get("run_id") == run.id else [])
    out.append(f"<h1>Execution report: {_e(project.name)}</h1><p class='muted'>{_e(' | '.join(where))}</p>")
    if "stable" in s:
        rounds = len(s.get("rounds") or [])
        if s["stable"]:
            out.append(f"<div class='verdict ok'><b>No flaky test and no false failure was found</b> ({rounds} round(s)). Failures below point to the application.</div>")
        else:
            names = [u["test"] for u in cfg.get("unstable") or []] if cfg.get("run_id") == run.id else (s.get("rounds") or [{}])[-1].get("unstable", [])
            out.append(f"<div class='verdict no'><b>{len(names)} test(s) cannot be trusted yet</b> after {rounds} round(s). Check these before the push: {_e(', '.join(names[:20]))}</div>" if names else "<div class='verdict no'><b>No test ran</b>, so there is no result to trust yet.</div>")
    out.append("<div class='kpis'>" + "".join(f"<div class='kpi'><span class='muted'>{k}</span><b>{_e(s.get(k.lower().replace(' ', '_'), 0))}</b></div>" for k in ["Total", "Passed", "Failed", "Flaky", "Blocked", "Needs human", "Not verified", "Skipped"]) + "</div>")
    changed = [x for x in db.scalars(select(Script).where(Script.project_id == project.id, Script.kind == "changed").order_by(Script.path))]
    if changed:
        out.append("<h2>Existing files that were changed</h2><p>Each addition is marked with a comment in the file.</p><table><thead><tr><th>File</th><th>What was added</th><th>Your review</th></tr></thead><tbody>"
                   + "".join(f"<tr><td><code>{_e(x.path)}</code></td><td>{_e((x.quality or {}).get('note'))}</td><td>{_e((x.quality or {}).get('review', 'waiting'))}</td></tr>" for x in changed) + "</tbody></table>")
    out.append("<h2>Test cases</h2><div class='filters'>" + "".join(f"<button type='button' data-show='{k}' aria-pressed='{'true' if k == 'all' else 'false'}'>{t}</button>" for k, t in [("all", "All"), ("failed", "Failed"), ("flaky", "Flaky"), ("passed", "Passed"), ("other", "Skipped or not verified")]) + "</div>")
    out.append(cases_section(db, project, run, opened))
    out.append(f"<script>{JS}</script></body></html>")
    return "".join(out)
