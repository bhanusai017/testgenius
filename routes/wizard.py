import json
from urllib.parse import urlparse

from flask import Blueprint, flash, redirect, render_template, request, session, url_for

from rules.test_generator import (
    LLMGenerationError,
    generate_test_cases,
    generate_test_cases_with_llm,
)
from database.database import get_db
from testing.selenium_runner import analyze_application, validate_sut_url


wizard_bp = Blueprint("wizard", __name__)


@wizard_bp.get("/start")
def start():
    session.pop("wizard", None)
    step = 1 if request.args.get("step") == "1" else 0
    return render_template("wizard.html", step=step)


@wizard_bp.post("/wizard/application")
def add_application():
    url = request.form.get("url", "").strip()
    try:
        url = validate_sut_url(url)
    except ValueError:
        flash("Please enter a valid website URL.", "error")
        return redirect(url_for("wizard.start") + "?step=1")

    try:
        analysis = analyze_application(url)
    except RuntimeError as error:
        flash("TestGenius could not open the application. Please check the URL and try again.", "error")
        session["wizard"] = {
            "url": url,
            "technical_error": str(error),
            "step": 1,
        }
        return redirect(url_for("wizard.what_to_test"))

    with get_db() as db:
        row = db.execute(
            "SELECT id FROM sut_applications WHERE url=? ORDER BY id DESC LIMIT 1",
            (url,),
        ).fetchone()
        if row:
            app_id = row["id"]
            db.execute(
                "UPDATE sut_applications SET name=?,analysis_json=?,last_analyzed_at=datetime('now') WHERE id=?",
                (analysis.get("title") or url, json.dumps(analysis), app_id),
            )
        else:
            cur = db.execute(
                """INSERT INTO sut_applications(name,url,description,testable_features,is_sample,analysis_json,last_analyzed_at)
                   VALUES(?,?,?,?,0,?,datetime('now'))""",
                (
                    analysis.get("title") or url,
                    url,
                    "Application added through the guided testing assistant",
                    "Automatically detected interface elements",
                    json.dumps(analysis),
                ),
            )
            app_id = cur.lastrowid
        db.execute(
            "INSERT INTO test_sessions(application_id,name,target_url,status) VALUES(?,?,?,'ready')",
            (app_id, analysis.get("title") or url, url),
        )
    session["wizard"] = {
        "url": url,
        "name": analysis.get("title") or url,
        "analysis": analysis,
        "step": 2,
    }
    flash("Application added successfully.", "success")
    return redirect(url_for("wizard.what_to_test"))


@wizard_bp.get("/wizard/what-to-test")
def what_to_test():
    state = session.get("wizard", {})
    if not state.get("url"):
        return redirect(url_for("wizard.start") + "?step=1")
    return render_template("wizard.html", step=2, state=state)


@wizard_bp.post("/wizard/generate")
def generate():
    state = session.get("wizard", {})
    if not state.get("url"):
        return redirect(url_for("wizard.start") + "?step=1")

    choice = request.form.get("choice", "Everything")
    description = request.form.get("description", "").strip()
    llm_provider = request.form.get("llm_provider", "ollama").strip()
    llm_endpoint = request.form.get("llm_endpoint", "").strip()
    llm_model = request.form.get("llm_model", "").strip()
    llm_api_key = request.form.get("llm_api_key", "").strip()
    if description:
        choice = "Custom"

    with get_db() as db:
        app_row = db.execute(
            "SELECT * FROM sut_applications WHERE url=? ORDER BY id DESC LIMIT 1",
            (state["url"],),
        ).fetchone()
        analysis = state.get("analysis") or json.loads(app_row["analysis_json"] or "{}") if app_row else state.get("analysis") or {}

        title = "Login" if choice == "Login" else choice
        requirements_text = description or {
            "Login": "Check that users can log in, use an incorrect password safely, and cannot submit empty login fields.",
            "Forms": "Check that important forms accept valid information and clearly validate invalid or missing information.",
            "Buttons & Links": "Check that important visible buttons and links respond safely and lead to the correct page.",
            "Main Features": "Check the most important visible features described on the application.",
            "Everything": "Check the application is reachable, identify login or search behavior, and test important forms and links safely.",
        }.get(choice, "Check the main visible application behavior safely.")

        req = db.execute(
            "INSERT INTO requirements(title,content) VALUES(?,?)",
            (title, "{}\nApplication: {}\nURL: {}".format(
                requirements_text, state.get("name") or "Web application", state["url"]
            )),
        )
        req_id = req.lastrowid
        if llm_provider == "rule-based":
            general = generate_test_cases(requirements_text, req_id)
        else:
            try:
                general = generate_test_cases_with_llm(
                    requirements_text,
                    req_id,
                    provider=llm_provider,
                    endpoint=llm_endpoint or None,
                    model=llm_model or None,
                    api_key=llm_api_key or None,
                )
            except LLMGenerationError as error:
                general = generate_test_cases(requirements_text, req_id)
                provider_name = {
                    "ollama": "Ollama",
                    "openai-compatible": "OpenAI-compatible LLM",
                }.get(llm_provider, llm_provider)
                flash(
                    "{} unavailable; rule-based test cases were generated instead. "
                    "{}".format(provider_name, error),
                    "error",
                )

        # Add simple Selenium-oriented cards when elements were discovered.
        forms = analysis.get("forms", [])
        generated = []
        for form_index, form in enumerate(forms[:3]):
            fields = form.get("fields", [])
            submit = (form.get("buttons") or [{}])[0]
            generated.extend([
                {
                    "requirement_id": req_id,
                    "case_key": "TC-{:02d}".format(len(generated) + 1),
                    "scenario": "Valid {} interaction".format(form.get("name") or "form"),
                    "steps": "Open the application\nEnter valid test data\nSubmit the form",
                    "expected_result": "The form accepts valid information and the application continues normally.",
                    "test_type": "Positive",
                    "preconditions": "The application is open and the form is visible.",
                    "test_data": "{}",
                    "priority": "High",
                    "target_element": submit.get("text") or "Submit",
                    "selector_type": "css",
                    "selector_value": "#{} button[type='submit'], #{} input[type='submit'], form:nth-of-type({}) button[type='submit']".format(
                        form.get("id") or "form", form.get("id") or "form", form_index + 1
                    ),
                },
                {
                    "requirement_id": req_id,
                    "case_key": "TC-{:02d}".format(len(generated) + 2),
                    "scenario": "Empty or invalid form information",
                    "steps": "Open the application\nLeave required fields empty\nSubmit the form",
                    "expected_result": "The application shows a clear validation message or does not accept invalid information.",
                    "test_type": "Negative",
                    "preconditions": "The application is open and the form is visible.",
                    "test_data": "{}",
                    "priority": "High",
                    "target_element": submit.get("text") or "Submit",
                    "selector_type": "css",
                    "selector_value": "#{} button[type='submit'], #{} input[type='submit'], form:nth-of-type({}) button[type='submit']".format(
                        form.get("id") or "form", form.get("id") or "form", form_index + 1
                    ),
                },
            ])
        if not generated:
            for index, item in enumerate(general[:6], 1):
                item["case_key"] = "TC-{:02d}".format(index)
                item["selector_type"] = "css"
                item["selector_value"] = "body"
                item["preconditions"] = "The application is reachable."
                item["test_data"] = "{}"
                item["priority"] = "High" if item["test_type"] == "Positive" else "Medium"
                item["target_element"] = "Page"
                generated.append(item)

        db.executemany(
            """INSERT INTO test_cases
               (requirement_id,case_key,scenario,steps,expected_result,test_type,
                preconditions,test_data,priority,target_element,selector_type,selector_value)
               VALUES(:requirement_id,:case_key,:scenario,:steps,:expected_result,:test_type,
                      :preconditions,:test_data,:priority,:target_element,:selector_type,:selector_value)""",
            generated,
        )
    state["step"] = 3
    state["choice"] = choice
    session["wizard"] = state
    return redirect(url_for("wizard.test_cases"))


@wizard_bp.get("/wizard/test-cases")
def test_cases():
    state = session.get("wizard", {})
    with get_db() as db:
        rows = db.execute(
            """SELECT tc.* FROM test_cases tc
               JOIN requirements r ON r.id=tc.requirement_id
               WHERE r.title=? ORDER BY tc.id DESC LIMIT 30""",
            (("Login" if state.get("choice") == "Login" else state.get("choice") or "Everything"),),
        ).fetchall()
    if not rows:
        with get_db() as db:
            rows = db.execute(
                """SELECT * FROM test_cases WHERE case_key LIKE 'TC-%'
                   ORDER BY id DESC LIMIT 30"""
            ).fetchall()
    return render_template("wizard.html", step=3, state=state, cases=[dict(row) for row in rows])


@wizard_bp.get("/wizard/run")
def run_tests():
    state = session.get("wizard", {})
    if not state.get("url"):
        return redirect(url_for("wizard.start") + "?step=1")
    choice = state.get("choice")
    with get_db() as db:
        rows = db.execute(
            """SELECT tc.id FROM test_cases tc
               JOIN requirements r ON r.id=tc.requirement_id
               WHERE r.title=? ORDER BY tc.id DESC LIMIT 30""",
            (("Login" if choice == "Login" else choice or "Everything"),),
        ).fetchall()
    if not rows:
        with get_db() as db:
            rows = db.execute(
                "SELECT id FROM test_cases WHERE case_key LIKE 'TC-%' ORDER BY id DESC LIMIT 30"
            ).fetchall()
    return render_template(
        "wizard.html",
        step=4,
        state=state,
        wizard_case_ids=[row["id"] for row in rows],
    )


@wizard_bp.post("/wizard/run")
def run():
    return redirect(url_for("execution.execution"))


@wizard_bp.get("/wizard/results")
def results():
    state = session.get("wizard", {})
    with get_db() as db:
        latest = db.execute(
            "SELECT * FROM test_runs ORDER BY id DESC LIMIT 1"
        ).fetchone()
        counts = db.execute(
            """SELECT
               COUNT(*) AS total,
               SUM(CASE WHEN status='passed' THEN 1 ELSE 0 END) AS passed,
               SUM(CASE WHEN status='failed' THEN 1 ELSE 0 END) AS failed,
               SUM(CASE WHEN status='error' THEN 1 ELSE 0 END) AS errors
               FROM test_results WHERE run_id=?""",
            (latest["id"],),
        ).fetchone() if latest else None
        rows = db.execute(
            """SELECT tr.*,tc.scenario FROM test_results tr
               LEFT JOIN test_cases tc ON tc.id=tr.test_case_id
               WHERE tr.run_id=? ORDER BY tr.id""",
            (latest["id"],),
        ).fetchall() if latest else []
    return render_template(
        "wizard.html",
        step=5,
        state=state,
        counts=dict(counts) if counts else {"total": 0, "passed": 0, "failed": 0, "errors": 0},
        results=[dict(row) for row in rows],
    )


@wizard_bp.get("/wizard/report")
def report():
    state = session.get("wizard", {})
    with get_db() as db:
        latest = db.execute("SELECT * FROM test_runs ORDER BY id DESC LIMIT 1").fetchone()
        counts = db.execute(
            """SELECT COUNT(*) AS total,
               SUM(CASE WHEN status='passed' THEN 1 ELSE 0 END) AS passed,
               SUM(CASE WHEN status='failed' THEN 1 ELSE 0 END) AS failed,
               SUM(CASE WHEN status='error' THEN 1 ELSE 0 END) AS errors
               FROM test_results WHERE run_id=?""",
            (latest["id"],),
        ).fetchone() if latest else None
        defects = db.execute("SELECT COUNT(*) FROM defects").fetchone()[0]
    return render_template(
        "wizard.html",
        step=6,
        state=state,
        latest=dict(latest) if latest else None,
        counts=dict(counts) if counts else {"total": 0, "passed": 0, "failed": 0, "errors": 0},
        defect_count=defects,
    )
