import json
import os
import time
from urllib.parse import urlparse
from uuid import uuid4

from flask import Blueprint, flash, redirect, render_template, request, url_for

from rules.test_generator import generate_test_cases
from rules.defect_risk import assess_failure
from database.database import get_db
from testing.selenium_runner import analyze_application, validate_sut_url


test_application_bp = Blueprint("test_application", __name__)

SAMPLE_APPLICATIONS = [
    {
        "key": "demo",
        "name": "Demo Login & Search",
        "url": "http://127.0.0.1:5000/sample/application",
        "description": "Safe local demo with login, search, and validation behavior.",
        "testable_features": "Login form, search input, validation",
    }
]


def _sample_url(key):
    return next((item["url"] for item in SAMPLE_APPLICATIONS if item["key"] == key), None)


@test_application_bp.get("/sample/application")
def sample_application():
    return (
        """<!doctype html><html><head><title>Demo Login & Search</title></head>
        <body><main><h1>Demo Login & Search</h1>
        <form id="login-form"><label>Username <input name="username" required></label>
        <label>Password <input name="password" type="password" required></label>
        <button type="submit">Login</button></form>
        <form id="search-form"><label>Search <input name="q"></label>
        <button type="submit">Search</button></form></main>
        <script>document.querySelectorAll('form').forEach(form => form.addEventListener('submit', event => {
          event.preventDefault();
          const data = new FormData(form);
          const empty = Array.from(form.querySelectorAll('[required]')).some(field => !field.value);
          const message = document.createElement('p');
          message.id = 'result';
          message.textContent = empty ? 'Validation error: required fields are missing.' : 'Action completed successfully.';
          form.appendChild(message);
        }));</script></body></html>""",
        200,
        {"Content-Type": "text/html"},
    )


@test_application_bp.get("/test-application")
def test_application():
    reset_selection = request.args.get("reset") == "1"
    with get_db() as db:
        applications = db.execute(
            "SELECT * FROM sut_applications ORDER BY id DESC"
        ).fetchall()
        application_items = [dict(row) for row in applications]
        latest_analysis = None
        if application_items and not reset_selection:
            latest_analysis = json.loads(application_items[0]["analysis_json"] or "{}")
        latest_session = db.execute(
            "SELECT * FROM test_sessions ORDER BY id DESC LIMIT 1"
        ).fetchone()
        if latest_session:
            counts = db.execute(
                """SELECT COUNT(*) AS total,
                   SUM(CASE WHEN status='passed' THEN 1 ELSE 0 END) AS passed,
                   SUM(CASE WHEN status='failed' THEN 1 ELSE 0 END) AS failed,
                   SUM(CASE WHEN status='error' THEN 1 ELSE 0 END) AS errors
                   FROM test_results WHERE run_id=?""",
                (latest_session["id"],),
            ).fetchone()
        else:
            counts = None
    return render_template(
        "test_application.html",
        applications=application_items,
        latest_analysis=latest_analysis,
        samples=SAMPLE_APPLICATIONS,
        latest_session=dict(latest_session) if latest_session else None,
        current_counts=dict(counts) if counts else None,
    )


@test_application_bp.post("/test-application/connect")
def connect_application():
    url = request.form.get("url", "").strip()
    sample_key = request.form.get("sample", "").strip()
    if sample_key:
        url = _sample_url(sample_key) or url
    try:
        url = validate_sut_url(url)
        analysis = analyze_application(url)
    except (ValueError, RuntimeError) as error:
        flash(str(error), "error")
        return redirect(url_for("test_application.test_application"))

    name = request.form.get("name", "").strip() or analysis["title"] or url
    with get_db() as db:
        existing = db.execute(
            "SELECT id FROM sut_applications WHERE url=? ORDER BY id DESC LIMIT 1", (url,)
        ).fetchone()
        if existing:
            application_id = existing["id"]
            db.execute(
                """UPDATE sut_applications SET name=?, analysis_json=?, last_analyzed_at=datetime('now')
                   WHERE id=?""",
                (name[:160], json.dumps(analysis), application_id),
            )
        else:
            cursor = db.execute(
                """INSERT INTO sut_applications(name, url, description, testable_features,
                   is_sample, analysis_json, last_analyzed_at)
                   VALUES (?, ?, ?, ?, ?, ?, datetime('now'))""",
                (name[:160], url, "Application analyzed through Selenium",
                 "Discovered interactive elements", 1 if sample_key else 0,
                 json.dumps(analysis)),
            )
            application_id = cursor.lastrowid
        session = db.execute(
            "INSERT INTO test_sessions(application_id, name, target_url, status) VALUES (?, ?, ?, 'ready')",
            (application_id, name[:160], url),
        )
        session_id = session.lastrowid
    flash("Application Connected ✓: {}".format(analysis["title"] or url), "success")
    if request.form.get("return_to") == "overview":
        return redirect(url_for("dashboard.dashboard") + "#sut-analysis")
    return redirect(url_for("test_application.test_application") + "?session={}&step=2#analyze".format(session_id))


@test_application_bp.post("/test-application/generate")
def generate_application_tests():
    url = request.form.get("url", "").strip()
    requirement = request.form.get("requirement", "").strip()
    try:
        url = validate_sut_url(url)
    except ValueError as error:
        flash(str(error), "error")
        return redirect(url_for("test_application.test_application"))
    with get_db() as db:
        application = db.execute(
            "SELECT * FROM sut_applications WHERE url=? ORDER BY id DESC LIMIT 1", (url,)
        ).fetchone()
        if not application:
            flash("Connect and analyze the application before generating browser tests.", "error")
            return redirect(url_for("test_application.test_application"))
        analysis = json.loads(application["analysis_json"] or "{}")
        context_text = "{} | URL: {} | Visible page text: {}".format(
            analysis.get("title") or application["name"],
            application["url"],
            analysis.get("visible_text", "")[:3000],
        )
        requirement_row = db.execute(
            "INSERT INTO requirements(title, content) VALUES (?, ?)",
            (application["name"], "{}\nDiscovered context:\n{}".format(
                requirement or "Interact safely with the discovered application elements.",
                context_text,
            )),
        )
        requirement_id = requirement_row.lastrowid

        visible_text = (analysis.get("visible_text") or "").lower()
        page_title = (analysis.get("title") or application["name"]).lower()
        requirement_text = (requirement or "").lower()

        domain_signals = []
        if any(word in visible_text + " " + page_title + " " + requirement_text for word in ("login", "username", "password", "sign in")):
            domain_signals.append("login")
        if any(word in visible_text + " " + page_title + " " + requirement_text for word in ("search", "find", "filter")):
            domain_signals.append("search")
        if any(word in visible_text + " " + page_title + " " + requirement_text for word in ("cart", "shopping", "checkout", "product")):
            domain_signals.append("cart")

        generated = []
        forms = analysis.get("forms", [])
        for form_index, form in enumerate(forms):
            fields = form.get("fields", [])
            submit = (form.get("buttons") or [{}])[0]
            for test_type in ("Positive", "Negative", "Edge"):
                field_names = ", ".join(
                    field.get("text") or field.get("name") or field.get("placeholder") or field.get("tag")
                    for field in fields[:4]
                ) or "the detected form fields"
                if test_type == "Positive":
                    if "login" in domain_signals:
                        scenario = "{} - valid login credentials".format(analysis.get("title") or application["name"])
                        steps = "Open {}\nEnter a valid demo username\nEnter a valid demo password\nClick Login".format(application["url"])
                        expected = "A valid login moves the application to an authenticated page or displays a successful signed-in state."
                    elif "search" in domain_signals:
                        scenario = "{} - valid search query".format(analysis.get("title") or application["name"])
                        steps = "Open {}\nEnter a valid search term\nSubmit the search".format(application["url"])
                        expected = "Relevant search results or a clear no-results state is displayed."
                    else:
                        scenario = "{} - valid form interaction".format(form.get("name") or "Form {}".format(form_index + 1))
                        steps = "Open {}\nEnter valid benign test data\nSubmit the form".format(application["url"])
                        expected = "The form handles the valid interaction without a Selenium technical error."
                    test_data = json.dumps({field.get("name") or "field_{}".format(i): "test_value_{}".format(i) for i, field in enumerate(fields)})
                    priority = "High"
                elif test_type == "Negative":
                    scenario = "{} - invalid or missing input".format(form.get("name") or "Form {}".format(form_index + 1))
                    steps = "Open the application\nLeave required fields empty\nSubmit the form"
                    expected = "The application rejects or clearly validates missing input."
                    test_data = "{}"
                    priority = "High"
                else:
                    scenario = "{} - boundary input".format(form.get("name") or "Form {}".format(form_index + 1))
                    steps = "Open the application\nEnter a boundary-length benign value\nSubmit the form"
                    expected = "The application handles the boundary input consistently."
                    test_data = json.dumps({field.get("name") or "field_{}".format(i): "X"*i for i, field in enumerate(fields)})
                    priority = "Medium"
                generated.append({
                    "requirement_id": requirement_id,
                    "case_key": "TG-SUT-{}".format(uuid4().hex[:8].upper()),
                    "scenario": scenario,
                    "steps": steps,
                    "expected_result": expected,
                    "test_type": test_type,
                    "preconditions": "The application is reachable and {} is visible.".format(field_names),
                    "test_data": test_data,
                    "priority": priority,
                    "target_element": submit.get("text") or "Submit",
                    "selector_type": "css",
                    "selector_value": "form:nth-of-type({}) button[type='submit'], form:nth-of-type({}) input[type='submit']".format(form_index + 1, form_index + 1),
                })
        if not generated:
            for test_type in ("Positive", "Negative", "Edge"):
                generated.append({
                    "requirement_id": requirement_id,
                    "case_key": "TG-SUT-{}".format(uuid4().hex[:8].upper()),
                    "scenario": "{} - page availability check".format(test_type),
                    "steps": "Open the application\nVerify the page loads",
                    "expected_result": "The application remains reachable and the page title/URL is available.",
                    "test_type": test_type,
                    "preconditions": "The application URL is reachable.",
                    "test_data": "{}",
                    "priority": "Low",
                    "target_element": "Page body",
                    "selector_type": "css",
                    "selector_value": "body",
                })
        db.executemany(
            """INSERT INTO test_cases
               (requirement_id, case_key, scenario, steps, expected_result, test_type,
                preconditions, test_data, priority, target_element, selector_type, selector_value)
               VALUES (:requirement_id, :case_key, :scenario, :steps, :expected_result, :test_type,
                       :preconditions, :test_data, :priority, :target_element, :selector_type, :selector_value)""",
            generated,
        )
    flash("{} Selenium test cases generated.".format(len(generated)), "success")
    return redirect(url_for("test_cases.test_cases") + "?source=sut&step=3#generated")
