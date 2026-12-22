"""Small database access helpers shared by the Flask routes."""

from database.database import get_db


def row_to_dict(row):
    return dict(row) if row is not None else None


def latest_results(limit=8):
    with get_db() as db:
        rows = db.execute(
            """SELECT tr.*, tc.scenario
               FROM test_results tr
               LEFT JOIN test_cases tc ON tc.id = tr.test_case_id
               ORDER BY tr.id DESC LIMIT ?""",
            (limit,),
        ).fetchall()
    return [dict(row) for row in rows]


def get_summary():
    with get_db() as db:
        counts = db.execute(
            """SELECT COUNT(*) AS total,
               SUM(CASE WHEN status = 'passed' THEN 1 ELSE 0 END) AS passed,
               SUM(CASE WHEN status = 'failed' THEN 1 ELSE 0 END) AS failed
               FROM test_results"""
        ).fetchone()
        cases = db.execute("SELECT COUNT(*) AS total FROM test_cases").fetchone()["total"]
        defects = db.execute("SELECT COUNT(*) AS total FROM defects").fetchone()["total"]
        latest = db.execute(
            "SELECT status, completed_at FROM test_runs ORDER BY id DESC LIMIT 1"
        ).fetchone()
    return {
        "total_cases": cases,
        "total_executions": counts["total"] or 0,
        "passed": counts["passed"] or 0,
        "failed": counts["failed"] or 0,
        "defects": defects,
        "latest_run": dict(latest) if latest else None,
    }
