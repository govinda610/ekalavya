"""Rehearse the curriculum seed on a COPY of a data root (never the real one).

    cp -R ~/eklavya-combined /tmp/rehearsal_combined
    PYTHONPATH=src python scripts/rehearse_seed.py /tmp/rehearsal_combined

For every user under <root>/users/*, opens workspace/eklavya.db through the normal
`init_db` (so the seeder runs exactly as at login), and compares a before/after snapshot of
EVERY table: row counts, and a per-row hash keyed by rowid. Rules checked:
  - tables other than curriculum, pillars, ratings, concept_bridges: unchanged (counts + rows)
  - curriculum, pillars, ratings: every pre-existing row byte-identical (only additions)
  - concept_bridges: may be new
Exits non-zero if any rule is broken.
"""

import hashlib
import os
import sqlite3
import sys
from pathlib import Path

ADDITIVE = {"curriculum", "pillars", "ratings", "concept_bridges"}


def snapshot(db: Path) -> dict[str, dict[int, str]]:
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        tables = [r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        snap = {}
        for t in tables:
            rows = {}
            for rowid, *vals in conn.execute(f'SELECT rowid, * FROM "{t}"'):
                rows[rowid] = hashlib.sha256(repr(vals).encode()).hexdigest()
            snap[t] = rows
        return snap
    finally:
        conn.close()


def main(root: Path) -> int:
    os.environ["EKLAVYA_DATA_ROOT"] = str(root)
    from eklavya import config
    from eklavya.db import init_db

    failures = 0
    for user_dir in sorted((root / "users").iterdir()):
        db = user_dir / "workspace" / "eklavya.db"
        if not db.exists():
            continue
        config.set_current_home(user_dir)
        before = snapshot(db)
        init_db(db)
        after = snapshot(db)
        print(f"\n== user {user_dir.name}")
        print(f"{'table':<24}{'before':>8}{'after':>8}{'added':>7}  old rows identical")
        for t in sorted(set(before) | set(after)):
            b, a = before.get(t, {}), after.get(t, {})
            identical = all(a.get(k) == h for k, h in b.items())
            changed = [t] if t not in ADDITIVE and (len(a) != len(b) or not identical) else []
            if t in ADDITIVE and not identical:
                changed = [t]
            if changed:
                failures += 1
            flag = "" if not changed else "  <-- VIOLATION"
            if len(a) != len(b) or flag or t in ADDITIVE:
                print(f"{t:<24}{len(b):>8}{len(a):>8}{len(a) - len(b):>7}  {'yes' if identical else 'NO'}{flag}")
        same = sum(1 for t in before if t not in ADDITIVE and before[t] == after.get(t))
        print(f"({same} other tables unchanged, row-for-row)")
        conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        for label, q in (
            ("pillars", "SELECT COUNT(*) FROM pillars WHERE name IN ('Python Fundamentals','Python Object Model')"),
            ("concepts", "SELECT COUNT(*) FROM curriculum WHERE pillar IN ('Python Fundamentals','Python Object Model')"),
            ("ratings", "SELECT COUNT(*) FROM ratings WHERE pillar_id IN (SELECT id FROM pillars "
                        "WHERE name IN ('Python Fundamentals','Python Object Model'))"),
        ):
            print(f"python-basics {label}: {conn.execute(q).fetchone()[0]} rows now")
        conn.close()
    print("\nRESULT:", "FAIL" if failures else "OK (additive only)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]).resolve()))
