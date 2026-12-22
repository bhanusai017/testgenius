from flask import Blueprint, redirect, render_template, url_for

from database.database import get_db
from models.models import get_summary, latest_results


dashboard_bp = Blueprint("dashboard", __name__)


@dashboard_bp.get("/")
def dashboard():
    return render_template("wizard.html", step=0)


@dashboard_bp.get("/overview")
def overview():
    with get_db() as db:
        current_application = db.execute(
            "SELECT * FROM sut_applications ORDER BY id DESC LIMIT 1"
        ).fetchone()
        current_application_data = dict(current_application) if current_application else None
        if current_application_data and current_application_data.get("analysis_json"):
            import json
            current_application_data["analysis"] = json.loads(
                current_application_data["analysis_json"] or "{}"
            )
        sut_cases = db.execute(
            """SELECT tc.* FROM test_cases tc
               JOIN requirements r ON r.id=tc.requirement_id
               WHERE r.title IN (SELECT name FROM sut_applications)
               ORDER BY tc.id DESC LIMIT 12"""
        ).fetchall()
        failure_details = db.execute(
            """SELECT tr.case_key, tr.status, tr.actual_result, tr.error_message,
                      tr.duration_seconds, tr.screenshot_path, tc.scenario
               FROM test_results tr
               LEFT JOIN test_cases tc ON tc.id=tr.test_case_id
               WHERE tr.status IN ('failed','error')
               ORDER BY tr.id DESC LIMIT 10"""
        ).fetchall()
        recent_cases = db.execute(
            """SELECT tc.case_key, tc.scenario, tc.test_type, r.title AS requirement_title
               FROM test_cases tc JOIN requirements r ON r.id = tc.requirement_id
               ORDER BY tc.id DESC LIMIT 5"""
        ).fetchall()
        totals = db.execute(
               """SELECT SUM(CASE WHEN status IN ('passed', 'failed') THEN 1 ELSE 0 END) AS executed,
                  SUM(CASE WHEN status='passed' THEN 1 ELSE 0 END) AS passed,
                  SUM(CASE WHEN status='failed' THEN 1 ELSE 0 END) AS failed,
                  SUM(CASE WHEN status='blocked' THEN 1 ELSE 0 END) AS blocked,
                  COUNT(DISTINCT CASE WHEN status IN ('passed', 'failed')
                       THEN test_case_id END) AS covered_cases
                  FROM test_results"""
        ).fetchone()
        case_count = db.execute("SELECT COUNT(*) FROM test_cases").fetchone()[0]
        trend = db.execute(
               """SELECT date(created_at) AS day, COUNT(*) AS executed,
                  SUM(CASE WHEN status='passed' THEN 1 ELSE 0 END) AS passed,
                  SUM(CASE WHEN status='failed' THEN 1 ELSE 0 END) AS failed
                  FROM test_results
                  WHERE status IN ('passed', 'failed')
                  AND date(created_at) >= date('now', '-89 days')
                  GROUP BY date(created_at) ORDER BY day"""
        ).fetchall()
        top_failure = db.execute(
               """SELECT area, COUNT(*) AS failures FROM defects
                  GROUP BY area ORDER BY failures DESC, area LIMIT 1"""
        ).fetchone()
        high_risk_count = db.execute(
               "SELECT COUNT(*) FROM defects WHERE risk_level='High'"
        ).fetchone()[0]
        requirement_count = db.execute("SELECT COUNT(*) FROM requirements").fetchone()[0]
    executed = totals["executed"] or 0
    coverage = round((totals["covered_cases"] or 0) * 100 / case_count) if case_count else 0
    passed = totals["passed"] or 0
    failed = totals["failed"] or 0
    insights = []
    if executed:
        if top_failure:
               insights.append({
                   "kind": "risk",
                   "title": "Observed failures in {}".format(top_failure["area"]),
                   "detail": "{} failed result{} recorded in this area.".format(
                       top_failure["failures"], "" if top_failure["failures"] == 1 else "s"
                   ),
                   "href": "/defects",
                   "action": "Review defect details",
               })
        else:
               insights.append({
                   "kind": "success",
                   "title": "No failures recorded",
                   "detail": "{} test result{} recorded with no observed failures.".format(
                       executed, "" if executed == 1 else "s"
                   ),
                   "href": "/execution",
                   "action": "View execution history",
               })
        insights.append({
               "kind": "coverage",
               "title": "Execution coverage",
               "detail": "{} of {} test cases have at least one recorded result ({}%).".format(
                   totals["covered_cases"] or 0, case_count, coverage
               ),
               "href": "/test-cases",
               "action": "Review test cases",
        })
        if failed:
               insights.append({
                   "kind": "recommendation",
                   "title": "Review failed checks",
                   "detail": "{} failed result{} are available for investigation.".format(
                       failed, "" if failed == 1 else "s"
                   ),
                   "href": "/execution",
                   "action": "Open results",
               })
        elif passed:
               insights.append({
                   "kind": "recommendation",
                   "title": "Broaden execution coverage",
                   "detail": "Run the remaining unexecuted cases to expand observed coverage."
                   if coverage < 100 else "All current test cases have recorded results.",
                   "href": "/execution",
                   "action": "Open test execution",
               })
    return render_template(
        "dashboard.html",
        summary=get_summary(),
        activity=latest_results(),
        current_application=current_application_data,
        sut_cases=[dict(row) for row in sut_cases],
        failure_details=[dict(row) for row in failure_details],
        recent_cases=[dict(row) for row in recent_cases],
        coverage=coverage,
        trend=[dict(row) for row in trend],
        insights=insights,
        high_risk_count=high_risk_count,
        requirement_count=requirement_count,
    )
