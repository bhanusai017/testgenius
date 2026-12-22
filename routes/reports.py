import csv
import io

from flask import Blueprint, Response, render_template

from csv_safety import safe_row
from database.database import get_db


reports_bp = Blueprint("reports", __name__)


@reports_bp.get("/reports")
def reports():
    with get_db() as db:
        summary = db.execute(
            """SELECT COUNT(*) AS total,
               SUM(CASE WHEN status='passed' THEN 1 ELSE 0 END) AS passed,
               SUM(CASE WHEN status='failed' THEN 1 ELSE 0 END) AS failed,
               SUM(CASE WHEN status='error' THEN 1 ELSE 0 END) AS errors,
               SUM(CASE WHEN status='blocked' THEN 1 ELSE 0 END) AS blocked,
               COALESCE(SUM(duration_seconds), 0) AS execution_seconds
               FROM test_results"""
        ).fetchone()
        defect_count = db.execute("SELECT COUNT(*) FROM defects").fetchone()[0]
        case_counts = db.execute(
            """SELECT COUNT(DISTINCT tc.id) AS total,
               COUNT(DISTINCT CASE WHEN tr.status IN ('passed', 'failed')
                    THEN tr.test_case_id END) AS covered
               FROM test_cases tc LEFT JOIN test_results tr ON tr.test_case_id=tc.id"""
        ).fetchone()
        risk_counts = db.execute(
            "SELECT risk_level, COUNT(*) AS count FROM defects GROUP BY risk_level"
        ).fetchall()
        failures = db.execute(
            """SELECT tr.case_key, tr.status, tr.actual_result, tr.error_message,
                      tr.duration_seconds, tr.screenshot_path, tc.scenario
               FROM test_results tr LEFT JOIN test_cases tc ON tc.id=tr.test_case_id
               WHERE tr.status IN ('failed','error')
               ORDER BY tr.id DESC"""
        ).fetchall()
        high_risk = db.execute(
            "SELECT area, COUNT(*) AS count FROM defects WHERE risk_level='High' "
            "GROUP BY area ORDER BY count DESC, area"
        ).fetchall()
        module_rows = db.execute(
            """SELECT COALESCE(NULLIF(substr(tc.scenario, 1,
                      instr(tc.scenario || ':', ':') - 1), ''), 'Uncategorized') AS area,
               COUNT(*) AS total,
               SUM(CASE WHEN tr.status='failed' THEN 1 ELSE 0 END) AS failed
               FROM test_results tr LEFT JOIN test_cases tc ON tc.id=tr.test_case_id
               WHERE tr.status IN ('passed', 'failed')
               GROUP BY area ORDER BY total DESC, area LIMIT 6"""
        ).fetchall()
        run_rows = db.execute(
            """SELECT date(created_at) AS day, COUNT(*) AS total,
               SUM(CASE WHEN status='passed' THEN 1 ELSE 0 END) AS passed,
               SUM(CASE WHEN status='failed' THEN 1 ELSE 0 END) AS failed
               FROM test_results
               WHERE status IN ('passed', 'failed')
               AND date(created_at) >= date('now', '-89 days')
               GROUP BY date(created_at) ORDER BY day"""
        ).fetchall()
    total = summary["total"] or 0
    passed = summary["passed"] or 0
    failed = summary["failed"] or 0
    assertions = passed + failed
    coverage = (
        round(case_counts["covered"] * 100 / case_counts["total"], 1)
        if case_counts["total"] else 0
    )
    risk_distribution = {"High": 0, "Medium": 0, "Low": 0}
    for row in risk_counts:
        risk_distribution[row["risk_level"]] = row["count"]
    score = round(((passed * 100 / assertions) + coverage) / 2) if assertions else None
    data = {
        "total": total,
        "passed": passed,
        "failed": failed,
        "errors": summary["errors"] or 0,
        "blocked": summary["blocked"] or 0,
        "assertions": assertions,
        "pass_percent": round(passed * 100 / assertions, 1) if assertions else None,
        "failure_percent": round(failed * 100 / assertions, 1) if assertions else None,
        "coverage": coverage,
        "quality_score": score,
        "regression_health": (
            "Insufficient data" if not assertions
            else "Healthy" if not failed and coverage >= 90
            else "Needs review"
        ),
        "risk_distribution": risk_distribution,
        "defects": defect_count,
        "execution_seconds": round(summary["execution_seconds"] or 0, 3),
        "failures": [dict(row) for row in failures],
        "high_risk": [dict(row) for row in high_risk],
    }
    chart = {
        "labels": ["Passed", "Failed", "Not executable"],
        "values": [data["passed"], data["failed"], data["blocked"]],
        "run_labels": [row["day"] for row in run_rows],
        "run_values": [row["total"] for row in run_rows],
        "run_passed": [row["passed"] for row in run_rows],
        "run_failed": [row["failed"] for row in run_rows],
        "risk_values": [risk_distribution["High"], risk_distribution["Medium"],
                        risk_distribution["Low"]],
        "module_labels": [row["area"] or "Uncategorized" for row in module_rows],
        "module_values": [
            round(row["failed"] * 100 / row["total"], 1) if row["total"] else 0
            for row in module_rows
        ],
    }
    return render_template("reports.html", report=data, chart=chart)


@reports_bp.get("/reports/export.csv")
def export_report():
    with get_db() as db:
        rows = db.execute(
            """SELECT tr.id AS result_id, tr.case_key, tc.scenario, tr.status,
               tr.error_message, tr.duration_seconds, tr.created_at,
               d.area AS defect_area, d.risk_level
               FROM test_results tr LEFT JOIN test_cases tc ON tc.id=tr.test_case_id
               LEFT JOIN defects d ON d.test_result_id=tr.id ORDER BY tr.id"""
        ).fetchall()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Result ID", "Test Case ID", "Scenario", "Status", "Error",
                     "Execution seconds", "Executed at", "Defect area", "Risk level"])
    writer.writerows([safe_row(row) for row in rows])
    return Response(
        output.getvalue(), mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=testgenius-quality-report.csv"},
    )
