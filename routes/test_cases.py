import csv
import io

from flask import Blueprint, Response, flash, redirect, render_template, request, url_for

from csv_safety import safe_row
from database.database import get_db


test_cases_bp = Blueprint("test_cases", __name__)
VALID_TYPES = {"Positive", "Negative", "Edge"}
VALID_METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE"}


@test_cases_bp.get("/test-cases")
def test_cases():
    with get_db() as db:
        rows = db.execute(
            """SELECT tc.*, r.title AS requirement_title,
               (SELECT tr.status FROM test_results tr WHERE tr.test_case_id=tc.id
                ORDER BY tr.id DESC LIMIT 1) AS latest_status
               FROM test_cases tc JOIN requirements r ON r.id = tc.requirement_id
               ORDER BY tc.id DESC"""
        ).fetchall()
    return render_template("test_cases.html", cases=[dict(row) for row in rows])


@test_cases_bp.post("/test-cases/<int:case_id>/edit")
def edit_test_case(case_id):
    scenario = request.form.get("scenario", "").strip()
    steps = request.form.get("steps", "").strip()
    expected = request.form.get("expected_result", "").strip()
    test_type = request.form.get("test_type", "")
    method = request.form.get("http_method", "").upper()
    path = request.form.get("api_path", "").strip()
    status_text = request.form.get("expected_status", "").strip()
    if not scenario or not steps or not expected or test_type not in VALID_TYPES:
        flash("Scenario, steps, expected result, and a valid test type are required.", "error")
        return redirect(url_for("test_cases.test_cases"))
    if method and method not in VALID_METHODS:
        flash("Choose a supported HTTP method.", "error")
        return redirect(url_for("test_cases.test_cases"))
    if (method or path or status_text) and not (method and path and status_text):
        flash("An API check needs all three: method, path, and expected HTTP status.", "error")
        return redirect(url_for("test_cases.test_cases"))
    if path and (not path.startswith("/") or "://" in path or "\r" in path or "\n" in path):
        flash("API path must be a relative path beginning with /.", "error")
        return redirect(url_for("test_cases.test_cases"))
    try:
        expected_status = int(status_text) if status_text else None
    except ValueError:
        expected_status = None
    if status_text and (expected_status is None or not 100 <= expected_status <= 599):
        flash("Expected HTTP status must be between 100 and 599.", "error")
        return redirect(url_for("test_cases.test_cases"))
    with get_db() as db:
        updated = db.execute(
            """UPDATE test_cases SET scenario=?, steps=?, expected_result=?, test_type=?,
               http_method=?, api_path=?, expected_status=? WHERE id=?""",
            (scenario, steps, expected, test_type, method or None, path or None,
             expected_status, case_id),
        ).rowcount
    flash("Test case updated." if updated else "Test case not found.", "success" if updated else "error")
    return redirect(url_for("test_cases.test_cases"))


@test_cases_bp.post("/test-cases/<int:case_id>/delete")
def delete_test_case(case_id):
    with get_db() as db:
        deleted = db.execute("DELETE FROM test_cases WHERE id=?", (case_id,)).rowcount
    flash("Test case deleted." if deleted else "Test case not found.",
          "success" if deleted else "error")
    return redirect(url_for("test_cases.test_cases"))


@test_cases_bp.get("/test-cases/export.csv")
def export_test_cases():
    with get_db() as db:
        rows = db.execute(
            """SELECT tc.case_key, r.title AS requirement, tc.scenario, tc.steps,
               tc.expected_result, tc.test_type, tc.http_method, tc.api_path, tc.expected_status
               FROM test_cases tc JOIN requirements r ON r.id=tc.requirement_id
               ORDER BY tc.id"""
        ).fetchall()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Test Case ID", "Requirement", "Scenario", "Steps", "Expected Result",
                     "Test Type", "HTTP Method", "API Path", "Expected Status"])
    writer.writerows([safe_row(row) for row in rows])
    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=testgenius-test-cases.csv"},
    )
