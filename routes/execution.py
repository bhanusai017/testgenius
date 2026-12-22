import time
import os
from pathlib import Path
from uuid import uuid4
from urllib.parse import urlparse

from flask import Blueprint, flash, redirect, render_template, request, url_for

from rules.defect_risk import assess_failure
from database.database import get_db
from testing.pytest_runner import execute_api_cases
from testing.selenium_runner import validate_sut_url


execution_bp = Blueprint("execution", __name__)


@execution_bp.post("/execution/run-selenium")
def run_selenium_tests():
    selected = request.form.getlist("case_ids")
    target_url = request.form.get("target_url", "").strip()
    try:
        target_url = validate_sut_url(target_url)
        ids = [int(value) for value in selected]
    except (ValueError, TypeError) as error:
        flash(str(error), "error")
        return redirect(url_for("execution.execution"))
    if not ids:
        flash("Select at least one Selenium test case.", "error")
        return redirect(url_for("execution.execution"))

    placeholders = ",".join("?" for _ in ids)
    with get_db() as db:
        cases = db.execute(
            """SELECT tc.*, r.title AS requirement_title
               FROM test_cases tc JOIN requirements r ON r.id=tc.requirement_id
               WHERE tc.id IN ({})""".format(placeholders),
            ids,
        ).fetchall()
        latest_session = db.execute(
            "SELECT id FROM test_sessions ORDER BY id DESC LIMIT 1"
        ).fetchone()
        run_cursor = db.execute(
            "INSERT INTO test_runs(run_type, target_url, status, session_id) VALUES ('selenium', ?, 'running', ?)",
            (target_url, latest_session["id"] if latest_session else None),
        )
        run_id = run_cursor.lastrowid

    try:
        from selenium import webdriver
        from selenium.common.exceptions import TimeoutException, NoSuchElementException, WebDriverException
        from selenium.webdriver.common.by import By
        from selenium.webdriver.chrome.options import Options
        from selenium.webdriver.support.ui import WebDriverWait
    except ImportError:
        elapsed = 0.0
        results = [{
            "test_case_id": case["id"], "case_key": case["case_key"], "status": "error",
            "error_message": "Selenium is not installed. Run pip install -r requirements.txt.",
            "actual_result": "Test could not start.", "duration_seconds": 0.0,
        } for case in cases]
        with get_db() as db:
            for result in results:
                db.execute(
                    """INSERT INTO test_results
                       (run_id,test_case_id,case_key,status,error_message,actual_result,duration_seconds)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (run_id, result["test_case_id"], result["case_key"], result["status"],
                     result["error_message"], result["actual_result"], result["duration_seconds"]),
                )
            db.execute("UPDATE test_runs SET status='failed',completed_at=datetime('now'),duration_seconds=? WHERE id=?",
                       (elapsed, run_id))
        flash("Selenium execution could not start; real technical errors were recorded.", "error")
        return redirect(url_for("execution.execution"))

    options = Options()
    options.add_argument("--headless=new")
    options.add_argument("--disable-gpu")
    options.add_argument("--no-sandbox")
    options.add_argument("--window-size=1280,900")
    try:
        driver = webdriver.Chrome(options=options)
        driver.set_page_load_timeout(20)
    except Exception as error:
        with get_db() as db:
            for case in cases:
                db.execute(
                    """INSERT INTO test_results
                       (run_id,test_case_id,case_key,status,error_message,actual_result,duration_seconds)
                       VALUES (?, ?, ?, 'error', ?, 'Browser could not start.', 0)""",
                    (run_id, case["id"], case["case_key"], "Browser/WebDriver unavailable: {}".format(error)),
                )
            db.execute("UPDATE test_runs SET status='failed',completed_at=datetime('now'),duration_seconds=? WHERE id=?",
                       (0.0, run_id))
        flash("Browser driver unavailable. No tests were marked passed.", "error")
        return redirect(url_for("execution.execution"))

    screenshot_dir = Path(__file__).resolve().parent.parent / "static" / "screenshots"
    screenshot_dir.mkdir(parents=True, exist_ok=True)
    results = []
    suite_started = time.monotonic()
    for case in cases:
        case_started = time.monotonic()
        status = "error"
        actual = ""
        error_message = ""
        screenshot_path = None
        try:
            driver.get(target_url)
            WebDriverWait(driver, 15).until(
                lambda browser: browser.execute_script("return document.readyState") in ("interactive", "complete")
            )
            before_text = (driver.find_element(By.TAG_NAME, "body").text or "").strip()
            before_url = driver.current_url
            if case["selector_value"]:
                try:
                    selector = (case["selector_value"] or "").split(",")[0].strip()
                    if selector.startswith("form"):
                        submit = WebDriverWait(driver, 8).until(
                            lambda browser: browser.find_element(By.CSS_SELECTOR, selector)
                        )
                    else:
                        submit = WebDriverWait(driver, 8).until(
                            lambda browser: browser.find_element(By.CSS_SELECTOR, selector)
                        )
                except (TimeoutException, NoSuchElementException):
                    submit = None
            else:
                submit = None

            fields = driver.find_elements(By.CSS_SELECTOR, "form input, form textarea")
            for index, field in enumerate(fields):
                try:
                    if not field.is_displayed() or not field.is_enabled():
                        continue
                    field_type = (field.get_attribute("type") or "text").lower()
                    if field_type in ("hidden", "submit", "button", "checkbox", "radio"):
                        continue
                    field.clear()
                    if case["test_type"] == "Negative":
                        continue
                    if case["test_type"] == "Edge":
                        field.send_keys("X" * min(500, (index + 1) * 40))
                    else:
                        field.send_keys("test_value_{}".format(index + 1))
                except WebDriverException as field_error:
                    raise RuntimeError("Could not interact with a form field: {}".format(field_error))

            if submit is not None:
                submit.click()
                WebDriverWait(driver, 10).until(
                    lambda browser: browser.execute_script("return document.readyState") in ("interactive", "complete")
                )

            after_url = driver.current_url
            after_text = (driver.find_element(By.TAG_NAME, "body").text or "").strip()
            actual = "URL: {} | Page title: {}".format(after_url, driver.title)
            if case["test_type"] == "Negative":
                status = "passed" if (
                    after_url == before_url
                    and (
                        after_text != before_text
                        or any(word in after_text.lower() for word in ("required", "invalid", "error", "empty"))
                    )
                ) else "failed"
                actual = ("Validation or unchanged-page behavior observed: " if status == "passed" else "No validation response was detected: ") + actual
            elif case["test_type"] == "Edge":
                status = "passed" if after_url and driver.title is not None else "failed"
                actual = "Application remained reachable after boundary input. " + actual
            else:
                changed = after_url != before_url or after_text != before_text
                status = "passed" if changed or submit is not None else "failed"
                actual = ("Form or page changed after interaction. " if changed else "Submit element was found, but no visible page or URL change was detected. ") + actual
            if status == "failed" and not error_message:
                error_message = "Observed browser behavior did not match the test's expected result."
        except (TimeoutException, NoSuchElementException, WebDriverException, RuntimeError) as error:
            status = "error"
            error_message = str(error)[:3000]
            actual = "The browser could not complete the test action."
            try:
                filename = "{}-{}.png".format(case["case_key"], uuid4().hex[:8])
                screenshot_path = str(screenshot_dir / filename)
                driver.save_screenshot(screenshot_path)
            except WebDriverException:
                screenshot_path = None
        except Exception as error:
            status = "error"
            error_message = "{}: {}".format(type(error).__name__, str(error))[:3000]
            actual = "An unexpected Selenium execution error occurred."
        duration = round(time.monotonic() - case_started, 3)
        if status != "passed" and screenshot_path is None:
            try:
                filename = "{}-{}.png".format(case["case_key"], uuid4().hex[:8])
                screenshot_path = str(screenshot_dir / filename)
                driver.save_screenshot(screenshot_path)
            except Exception:
                screenshot_path = None
        results.append({
            "test_case_id": case["id"], "case_key": case["case_key"], "status": status,
            "error_message": error_message or None, "actual_result": actual,
            "duration_seconds": duration, "screenshot_path": screenshot_path,
        })
    driver.quit()
    elapsed = round(time.monotonic() - suite_started, 3)

    with get_db() as db:
        for result in results:
            cursor = db.execute(
                """INSERT INTO test_results
                   (run_id,test_case_id,case_key,status,error_message,actual_result,duration_seconds,screenshot_path)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (run_id, result["test_case_id"], result["case_key"], result["status"],
                 result["error_message"], result["actual_result"], result["duration_seconds"],
                 (os.path.relpath(result["screenshot_path"], Path(__file__).resolve().parent.parent).replace("\\", "/")
                  if result["screenshot_path"] else None)),
            )
            if result["status"] == "failed":
                db.execute(
                    "INSERT INTO defects(test_result_id, area, risk_level, summary) VALUES (?, ?, ?, ?)",
                    (cursor.lastrowid, "Web application",
                     "High" if next(case for case in cases if case["id"] == result["test_case_id"])["priority"] == "High" else "Medium",
                     result["actual_result"][:2000]),
                )
        final_status = "failed" if any(item["status"] in ("failed", "error") for item in results) else "completed"
        db.execute(
            "UPDATE test_runs SET status=?,completed_at=datetime('now'),duration_seconds=? WHERE id=?",
            (final_status, elapsed, run_id),
        )

    counts = {status: sum(item["status"] == status for item in results) for status in ("passed", "failed", "error")}
    flash("Selenium suite finished: {} passed, {} failed, {} errors.".format(
        counts["passed"], counts["failed"], counts["error"]), "success" if counts["failed"] + counts["error"] == 0 else "error")
    return redirect(url_for("execution.execution"))


@execution_bp.get("/execution")
def execution():
    with get_db() as db:
        cases = db.execute(
            """SELECT tc.*, r.title AS requirement_title FROM test_cases tc
               JOIN requirements r ON r.id=tc.requirement_id ORDER BY tc.id DESC"""
        ).fetchall()
        runs = db.execute("SELECT * FROM test_runs ORDER BY id DESC LIMIT 10").fetchall()
        results = db.execute(
            """SELECT tr.*, tc.scenario FROM test_results tr
               LEFT JOIN test_cases tc ON tc.id=tr.test_case_id
               ORDER BY tr.id DESC LIMIT 30"""
        ).fetchall()
        latest_run = db.execute("SELECT * FROM test_runs ORDER BY id DESC LIMIT 1").fetchone()
        run_counts = db.execute(
            """SELECT COUNT(*) AS total,
               SUM(CASE WHEN status='passed' THEN 1 ELSE 0 END) AS passed,
               SUM(CASE WHEN status='failed' THEN 1 ELSE 0 END) AS failed,
               SUM(CASE WHEN status='blocked' THEN 1 ELSE 0 END) AS blocked
               FROM test_results WHERE run_id=?""",
            (latest_run["id"],),
        ).fetchone() if latest_run else None
    return render_template(
        "execution.html",
        cases=[dict(row) for row in cases],
        runs=[dict(row) for row in runs],
        results=[dict(row) for row in results],
        latest_run=dict(latest_run) if latest_run else None,
        run_counts=dict(run_counts) if run_counts else None,
    )


@execution_bp.post("/execution/run")
def run_tests():
    selected = request.form.getlist("case_ids")
    target_url = request.form.get("target_url", "").strip()
    parsed = urlparse(target_url)
    if not selected:
        flash("Select at least one test case to execute.", "error")
        return redirect(url_for("execution.execution"))
    if parsed.scheme not in ("http", "https") or not parsed.netloc or parsed.username or parsed.password:
        flash("Enter a valid HTTP or HTTPS target URL without credentials.", "error")
        return redirect(url_for("execution.execution"))
    try:
        ids = [int(value) for value in selected]
    except ValueError:
        flash("Invalid test case selection.", "error")
        return redirect(url_for("execution.execution"))

    placeholders = ",".join("?" for _ in ids)
    with get_db() as db:
        cases = db.execute(
            "SELECT * FROM test_cases WHERE id IN ({})".format(placeholders), ids
        ).fetchall()
        if len(cases) != len(set(ids)):
            flash("One or more selected test cases no longer exist.", "error")
            return redirect(url_for("execution.execution"))
        run_cursor = db.execute(
            "INSERT INTO test_runs(run_type, target_url) VALUES ('pytest-api', ?)", (target_url,)
        )
        run_id = run_cursor.lastrowid

    started = time.monotonic()
    try:
        results = execute_api_cases([dict(case) for case in cases], target_url)
    except Exception as error:
        results = [{
            "test_case_id": case["id"],
            "case_key": case["case_key"],
            "status": "failed",
            "error_message": "Execution could not start: {}".format(str(error)[:1000]),
            "duration_seconds": 0.0,
        } for case in cases]
    elapsed = time.monotonic() - started

    with get_db() as db:
        for result in results:
            cursor = db.execute(
                """INSERT INTO test_results
                   (run_id, test_case_id, case_key, status, error_message, duration_seconds)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (run_id, result["test_case_id"], result["case_key"], result["status"],
                 result["error_message"], result["duration_seconds"]),
            )
            if result["status"] == "failed":
                case = next(item for item in cases if item["id"] == result["test_case_id"])
                risk = assess_failure(case["scenario"], result["error_message"], case["test_type"])
                db.execute(
                    """INSERT INTO defects(test_result_id, area, risk_level, summary)
                       VALUES (?, ?, ?, ?)""",
                    (cursor.lastrowid, risk["area"], risk["risk_level"],
                     (result["error_message"] or "Test failed")[:2000]),
                )
        run_status = "failed" if any(item["status"] == "failed" for item in results) else "completed"
        db.execute(
            """UPDATE test_runs SET status=?, completed_at=datetime('now'),
               duration_seconds=? WHERE id=?""",
            (run_status, elapsed, run_id),
        )
    failed = sum(1 for item in results if item["status"] == "failed")
    blocked = sum(1 for item in results if item["status"] == "blocked")
    flash(
        "PyTest run finished: {} passed, {} failed, {} not executable.".format(
            len(results) - failed - blocked, failed, blocked
        ),
        "success" if not failed else "error",
    )
    return redirect(url_for("execution.execution"))
