"""Code review agent: suspected defects (plan section 7.6).

Compares code with approved requirements and looks for missing validation,
unhandled errors, calculation differences and common security weaknesses.
Every finding stays "suspected" until a person confirms it at gate G5.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..ai.layer import AILayer, to_confidence, chunk_text
from ..ingestion.code_index import SearchIndex, read_snippet, tokens
from ..ingestion.scoping import scope_filter
from ..models import Project, Repository, Requirement, now
from ..security import mask
from .defects import OPEN, Register

SYSTEM = """You are a senior code reviewer and tester. Compare the code with the approved requirements.
Report only real, evidenced problems: behaviour that differs from a requirement, missing validations,
unhandled errors, calculation differences (rates, rounding, order of operations) and OWASP Top 10 weaknesses.
Do not report style issues. Each finding is a suspected defect, so give your confidence honestly.
Output a JSON array of objects with keys: title, category (Requirement mismatch | Missing validation | Unhandled error |
Calculation difference | Security), file, line, rule_ref (requirement key or OWASP id), evidence, severity (Critical | High | Medium | Low), confidence (0 to 1)."""

CHECKS: list[tuple[str, str, str, re.Pattern[str], str, float]] = [
    ("SQL built by string concatenation", "Security", "OWASP A03", re.compile(r"""(?i)(execute|executeQuery|createQuery|query|raw)\s*\(\s*(f["']|["'][^"']*(select|insert|update|delete)[^"']*["']\s*\+|.*\+\s*\w+\s*\+\s*["'])"""), "High", 0.7),
    ("Hard-coded credential", "Security", "OWASP A07", re.compile(r"""(?i)\b(password|passwd|pwd|secret|api_?key|token)\b\s*[:=]\s*["'][^"'\s]{4,}["']"""), "High", 0.6),
    ("Dynamic code execution", "Security", "OWASP A03", re.compile(r"\b(eval|exec)\s*\(|new\s+Function\s*\("), "High", 0.6),
    ("Unencoded HTML output", "Security", "OWASP A03 (XSS)", re.compile(r"\.innerHTML\s*=|dangerouslySetInnerHTML|v-html=|\|\s*safe\b|Html\.Raw\("), "Medium", 0.5),
    ("TLS verification turned off", "Security", "OWASP A02", re.compile(r"(?i)verify\s*=\s*False|rejectUnauthorized\s*:\s*false|TrustAll|InsecureSkipVerify\s*:\s*true|ServerCertificateValidationCallback"), "High", 0.75),
    ("Weak hash for sensitive data", "Security", "OWASP A02", re.compile(r"""(?i)(md5|sha1)\s*\(|MessageDigest\.getInstance\(\s*["'](MD5|SHA-?1)["']"""), "Medium", 0.5),
    ("Insecure random for tokens", "Security", "OWASP A02", re.compile(r"Math\.random\(\)|new\s+Random\(\)|random\.random\(\)"), "Low", 0.35),
    ("Sensitive value written to logs", "Security", "OWASP A09", re.compile(r"""(?i)\b(log|logger|logging|console|print|printf|println|puts|System\.out|System\.err)(\.\w+)?\s*\([^)]*\b(password|passwd|token|secret|card_?number|ssn|otp)\b"""), "Medium", 0.5),
    ("Exception swallowed", "Unhandled error", "", re.compile(r"catch\s*\([^)]*\)\s*\{\s*\}|except(\s+\w+)?\s*:\s*pass\b|catch\s*\{\s*\}"), "Medium", 0.6),
    ("Stack trace printed instead of handled", "Unhandled error", "", re.compile(r"\.printStackTrace\(\)"), "Low", 0.5),
    ("Floating point type used for money", "Calculation difference", "", re.compile(r"(?i)\b(double|float)\s+\w*(premium|amount|price|total|tax|fee|rate)\w*"), "Medium", 0.5),
]
HANDLER = re.compile(r"""(@(Post|Put|Patch)Mapping|@app\.(post|put|patch)|router\.(post|put|patch)|\[Http(Post|Put|Patch)\]|app\.(post|put|patch)\()""")
VALIDATION = re.compile(r"(?i)@Valid|validate|schema|BaseModel|joi\.|zod|yup|ModelState\.IsValid|required|assert|check")


def _num(v: str) -> float | None:
    try:
        return float(v)
    except ValueError:
        return None


_SYNONYMS = {
    "exceed": "max", "maximum": "max", "cap": "max", "capped": "max", "most": "max", "upper": "max",
    "minimum": "min", "least": "min", "lower": "min", "floor": "min",
    "percentage": "rate", "percent": "rate", "pct": "rate",
    "discounts": "discount", "loadings": "loading", "drivers": "driver", "premiums": "premium", "taxes": "tax",
}
_STOP = {"the", "of", "is", "a", "an", "to", "be", "must", "shall", "not", "per", "and", "or", "in", "on", "for", "rate"}


def _norm_words(text: str) -> set[str]:
    words = re.findall(r"[a-z]+", re.sub(r"([a-z])([A-Z])", r"\1 \2", text).replace("_", " ").lower())
    return {_SYNONYMS.get(w, w) for w in words if w not in _STOP}


def _value_matches(cval: float, val: float, pct: bool) -> bool:
    if abs(cval - val) < 1e-9:
        return True
    if pct:
        return any(abs(cval - x) < 1e-9 for x in (val / 100, 1 + val / 100, 1 - val / 100))
    return False


def offline_findings(root: Path, index: dict, predicate, reqs: list[Requirement]) -> list[dict]:
    findings: list[dict] = []
    constants: list[tuple[str, float, str, int]] = []
    for f in index.get("files", []):
        if not predicate(f["path"]) or f["lang"] in ("json", "yaml", "xml", "csv", "gherkin", "toml", "ini", "properties", "gradle", "sql"):
            continue
        if re.search(r"(?i)(^|/)(test|tests|spec|__tests__)(/|$)|\.(spec|test)\.", f["path"]):
            continue
        try:
            lines = (root / f["path"]).read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for i, ln in enumerate(lines, start=1):
            for title, cat, ref, pat, sev, conf in CHECKS:
                if pat.search(ln):
                    findings.append({"title": title, "category": cat, "file": f["path"], "line": i, "rule_ref": ref, "evidence": mask(ln.strip())[:400], "severity": sev, "confidence": conf})
            if HANDLER.search(ln):
                body = "\n".join(lines[i : i + 25])
                if not VALIDATION.search(body + ln):
                    findings.append({"title": "Request handler without input validation", "category": "Missing validation", "file": f["path"], "line": i, "rule_ref": "OWASP A04", "evidence": ln.strip()[:300], "severity": "Medium", "confidence": 0.4})
            for m in re.finditer(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*[:=]\s*(\d+(?:\.\d+)?)\b", ln):
                name = m.group(1)
                if re.fullmatch(r"[A-Z][A-Z0-9_]+", name) or re.search(r"(?i)rate|factor|discount|loading|tax|min|max|limit|age|premium|step|fee|cap|threshold", name):
                    val = _num(m.group(2))
                    if val is not None:
                        constants.append((name, val, f["path"], i))
    # Calculation differences: approved requirement numbers versus code constants.
    # Each number in a requirement is matched to the constant whose name fits the
    # clause around the number best. A finding is raised only when no constant that
    # fits the clause holds the stated value.
    for r in reqs:
        text = f"{r.title}. {r.description}"
        for sentence in re.split(r"(?<=[.;])\s+|\n", text):
            sent_words = _norm_words(sentence)
            for clause in re.split(r",|\band\b|\bbut\b", sentence):
                clause_words = _norm_words(clause)
                for m in re.finditer(r"(\d+(?:\.\d+)?)\s*(%|percent)?", clause):
                    val, pct = float(m.group(1)), bool(m.group(2))
                    scored = []
                    for name, cval, path, line in constants:
                        nw = _norm_words(name)
                        c_hit = len(nw & clause_words)
                        if c_hit == 0:
                            continue
                        scored.append((2 * c_hit + len(nw & sent_words), name, cval, path, line))
                    if not scored:
                        continue
                    if any(_value_matches(c[2], val, pct) for c in scored):
                        continue
                    scored.sort(key=lambda c: -c[0])
                    score, name, cval, path, line = scored[0]
                    if score < 3:
                        continue
                    if not pct and abs(cval - val) / max(abs(val), 1) >= 0.5:
                        continue
                    findings.append({
                        "title": f"{name} is {cval:g} in code but {r.key} says {m.group(0).strip()}", "category": "Calculation difference",
                        "file": path, "line": line, "rule_ref": r.key, "evidence": f"Requirement: {r.description[:200]} | Code: {name} = {cval:g}",
                        "severity": "High", "confidence": 0.6,
                    })
    seen, out = set(), []
    for fd in findings:
        k = (fd["title"], fd["file"], fd["line"])
        if k not in seen:
            seen.add(k)
            out.append(fd)
    return out[:500]


def run(db: Session, project: Project, ai: AILayer, progress=lambda p, m="": None) -> dict:
    repo = db.scalar(select(Repository).where(Repository.project_id == project.id, Repository.role == "dev", Repository.status == "indexed"))
    if not repo:
        raise ValueError("Connect and index the dev repo first")
    root = Path(repo.local_path)
    predicate = scope_filter(repo.index.get("scope", {}), project.client, project.product)
    reqs = list(db.scalars(select(Requirement).where(Requirement.project_id == project.id, Requirement.status == "approved")))
    if ai.is_offline("defect_review"):
        findings = offline_findings(root, repo.index, predicate, reqs)
        by_rules = len(findings)
        ai.complete_json("defect_review", "", "", offline=lambda: None)
    else:
        findings = offline_findings(root, repo.index, predicate, reqs)
        by_rules = len(findings)
        search = SearchIndex(root)
        snippets = []
        seen: set = set()
        for r in reqs[:60]:
            for hit in search.search(f"{r.title} {r.description}", limit=3, path_filter=predicate):
                if (hit["path"], hit["start"]) in seen:
                    continue
                seen.add((hit["path"], hit["start"]))
                snippets.append(f"### {hit['path']} lines {hit['start']}-{hit['end']}\n{read_snippet(root, hit['path'], hit['start'], hit['end'])}")
        req_text = json.dumps([{"key": r.key, "title": r.title, "description": r.description, "details": r.details} for r in reqs], indent=1)
        chunks = chunk_text("\n\n".join(snippets), ai.context_limit_chars("defect_review", 150_000))
        for i, chunk in enumerate(chunks):
            progress(20 + int(70 * i / max(1, len(chunks))), f"Reviewing code part {i + 1} of {len(chunks)}")
            res = ai.complete_json("defect_review", SYSTEM, f"Approved requirements:\n{req_text[:60000]}\n\nCode:\n{chunk}", offline=lambda: [])
            findings.extend(res if isinstance(res, list) else (res.get("findings", []) if isinstance(res, dict) else []))
    findings = [fd for fd in findings if isinstance(fd, dict)]
    book = Register(db, project, "code_review", f"Code review of {now():%d %b %Y}")
    used: dict[str, int] = {}
    for i, fd in enumerate(findings):
        line_m = re.search(r"\d+", str(fd.get("line") or "0"))
        fields = {
            "title": str(fd.get("title", ""))[:500], "category": str(fd.get("category", "Requirement mismatch"))[:60],
            "file": str(fd.get("file", ""))[:500], "line": int(line_m.group()) if line_m else 0, "rule_ref": str(fd.get("rule_ref", ""))[:200],
            "evidence": mask(str(fd.get("evidence", ""))), "severity": str(fd.get("severity") or "Medium").strip().capitalize()[:10],
            "confidence": to_confidence(fd.get("confidence"), 0.5),
        }
        if i < by_rules:
            # The line number moves when code above it changes, so the key uses the code line itself.
            about = "" if fields["category"] == "Calculation difference" else fields["evidence"]
            base = "rule:" + hashlib.sha256("|".join((fields["file"], fields["rule_ref"], re.sub(r"\d+(\.\d+)?", "#", fields["title"]), re.sub(r"\s+", "", about))).encode()).hexdigest()[:32]
            used[base] = used.get(base, 0) + 1
            key = base if used[base] == 1 else f"{base}:{used[base]}"
            old = book.find(key) or next((d for d in book.rows if not d.match_key and d.id not in book.touched and (d.title, d.file) == (fields["title"], fields["file"])), None)
            book.report(key, old, **fields)
        else:
            old = book.find_similar(fields["file"], fields["title"])
            book.report(old.match_key if old and old.match_key else f"ai:{fields['file']}|{fields['title']}", old, **fields)
    fixed = 0
    approved = {r.key for r in reqs}
    for d in list(book.rows):
        if d.id in book.touched:
            continue
        out_of_scope = (root / d.file).exists() and not predicate(d.file)
        if out_of_scope or (d.category == "Calculation difference" and d.rule_ref not in approved):
            continue  # not looked at this time, so nothing is known about it
        if d.match_key.startswith("rule:"):
            # The built-in rules read every file each time, so a finding that is gone is fixed. AI findings can vary, so they stay.
            fixed += d.status in OPEN
            book.fixed(d)
        elif not d.match_key and d.status == "suspected":
            db.delete(d)  # written by a version that listed every finding again on each review
    db.flush()
    return {"count": len(findings), "fixed": fixed, "warnings": ai.warnings}
