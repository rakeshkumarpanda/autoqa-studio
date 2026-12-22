"""Keep an existing database working after an update, and tidy up after a sudden stop.

At startup the tables are compared with the models. Missing tables and columns are added,
and a SQLite database is copied to the backups folder first. Nothing is ever dropped or
rewritten, so an older copy of the app can still open the file.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from datetime import datetime
from pathlib import Path

from sqlalchemy import inspect, select, text
from sqlalchemy.engine import Engine

log = logging.getLogger("specpilot.upgrade")
KEEP_BACKUPS = 10
STOPPED = "AutoQA Studio was closed while this task was running, so it did not finish. Start it again."


def missing_columns(engine: Engine, metadata) -> tuple[list, list]:
    """Tables and columns the models have and the database does not."""
    seen = inspect(engine)
    names = set(seen.get_table_names())
    tables = [t for t in metadata.sorted_tables if t.name not in names]
    columns = []
    for t in metadata.sorted_tables:
        if t.name in names:
            have = {c["name"] for c in seen.get_columns(t.name)}
            columns += [c for c in t.columns if c.name not in have]
    return tables, columns


def _default_sql(col, dialect) -> str | None:
    """The value old rows get, as SQL. None when the model gives no fixed default."""
    d = col.default
    if d is None:
        return None
    value = d.arg if d.is_scalar else {"dict": {}, "list": []}.get(getattr(d.arg, "__name__", ""))
    if value is None:
        return None
    if isinstance(value, bool):
        return ("1" if value else "0") if dialect.name == "sqlite" else str(value).lower()
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, (dict, list)):
        value = json.dumps(value)
    return "'" + str(value).replace("'", "''") + "'"


def backup_sqlite(engine: Engine, folder: Path) -> Path | None:
    """Copy the database file with SQLite's own backup call, which is safe while the file is in use."""
    source = engine.url.database if engine.url.get_backend_name() == "sqlite" else None
    if not source or source == ":memory:" or not Path(source).exists():
        return None
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"specpilot-{datetime.now():%Y%m%d-%H%M%S-%f}.db"
    src, dst = sqlite3.connect(source), sqlite3.connect(target)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    for old in sorted(folder.glob("specpilot-*.db"))[:-KEEP_BACKUPS]:
        old.unlink(missing_ok=True)
    return target


def upgrade(engine: Engine, metadata, backups: Path) -> dict:
    """Bring the database up to the models. Safe to run at every start."""
    fresh = not inspect(engine).get_table_names()
    tables, columns = missing_columns(engine, metadata)
    copy = None
    if columns or (tables and not fresh):
        copy = backup_sqlite(engine, backups)
        if copy:
            log.info("Database backed up to %s before the upgrade", copy)
        elif engine.url.get_backend_name() != "sqlite":
            log.warning("Upgrading the database without a backup. Back up %s databases with your own tools.", engine.url.get_backend_name())
    metadata.create_all(engine)
    dialect = engine.dialect
    try:
        with engine.begin() as conn:
            for col in columns:
                table = dialect.identifier_preparer.format_table(col.table)
                kind = col.type.compile(dialect=dialect)
                name = dialect.identifier_preparer.format_column(col)
                default = _default_sql(col, dialect)
                # A required column without a default cannot be filled for old rows, so it stays optional in an upgraded file.
                rule = f" NOT NULL DEFAULT {default}" if default is not None and not col.nullable else (f" DEFAULT {default}" if default is not None else "")
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {kind}{rule}".replace(":", "\\:")))
    except Exception as exc:
        where = f" Your data is safe in {copy}." if copy else ""
        raise RuntimeError(f"The database could not be upgraded: {exc}.{where}") from exc
    if columns:
        log.info("Database upgraded: added %s", ", ".join(f"{c.table.name}.{c.name}" for c in columns))
    return {"tables": [t.name for t in tables], "columns": [f"{c.table.name}.{c.name}" for c in columns], "backup": str(copy or "")}


def recover_interrupted(db) -> dict:
    """Jobs, runs and repositories that were busy when the app stopped can never finish. Say so."""
    from .jobs import live
    from .models import Job, Repository, Run, RuntimePrompt, now

    counts = {"jobs": 0, "runs": 0}
    for j in db.scalars(select(Job).where(Job.status.in_(["queued", "running", "waiting"]))):
        if live(j.id):
            continue  # it is running in this process
        j.status, j.message, j.finished_at = "failed", STOPPED, now()
        counts["jobs"] += 1
    busy = {j.project_id for j in db.scalars(select(Job).where(Job.status.in_(["queued", "running", "waiting"])))}
    for r in db.scalars(select(Run).where(Run.status.in_(["queued", "running"]))):
        if r.project_id not in busy:
            r.status, r.finished_at = "interrupted", now()
            counts["runs"] += 1
    for repo in db.scalars(select(Repository).where(Repository.status == "cloning")):
        if repo.project_id not in busy:
            repo.status = "error"
    for p in db.scalars(select(RuntimePrompt).where(RuntimePrompt.status == "pending")):
        if p.project_id not in busy:
            p.status = "cancelled"
    if any(counts.values()):
        log.warning("Marked %s task(s) and %s run(s) as interrupted by the last shutdown", counts["jobs"], counts["runs"])
    return counts
