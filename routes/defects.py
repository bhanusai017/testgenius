from flask import Blueprint, render_template

from rules.defect_risk import model_status
from database.database import get_db


defects_bp = Blueprint("defects", __name__)


@defects_bp.get("/defects")
def defects():
    with get_db() as db:
        rows = db.execute(
            """SELECT d.*, tr.case_key, tr.created_at AS detected_at, tc.scenario,
               r.title AS requirement_title
               FROM defects d JOIN test_results tr ON tr.id=d.test_result_id
               LEFT JOIN test_cases tc ON tc.id=tr.test_case_id
               LEFT JOIN requirements r ON r.id=tc.requirement_id
               ORDER BY CASE d.risk_level WHEN 'High' THEN 1 WHEN 'Medium' THEN 2 ELSE 3 END,
               d.id DESC"""
        ).fetchall()
        risk_counts = db.execute(
            """SELECT risk_level, COUNT(*) AS count FROM defects
               GROUP BY risk_level"""
        ).fetchall()
    risks = {"High": 0, "Medium": 0, "Low": 0}
    for row in risk_counts:
        risks[row["risk_level"]] = row["count"]
    return render_template("defects.html", defects=[dict(row) for row in rows],
                           model_status=model_status(), risks=risks)
