import io

from database.database import get_db
from rules.test_generator import LLMGenerationError


def test_starts_with_real_sample_plans_and_no_execution_results(client):
    response = client.get("/")
    assert response.status_code == 200
    with get_db() as db:
        assert db.execute("SELECT COUNT(*) FROM test_cases").fetchone()[0] == 3
        assert db.execute("SELECT COUNT(*) FROM test_results").fetchone()[0] == 0


def test_start_testing_link_opens_application_step(client):
    response = client.get("/start?step=1")

    assert response.status_code == 200
    assert b"Step 1: Add Your Application" in response.data
    assert b"Start Testing" not in response.data


def test_requirement_submission_generates_three_test_types(client):
    response = client.post(
        "/requirements",
        data={
            "title": "Account registration",
            "content": "A user can register with a valid email address.",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"Requirement saved and 3 test ideas generated." in response.data
    with get_db() as db:
        types = db.execute(
            """SELECT test_type FROM test_cases
               WHERE requirement_id=(SELECT MAX(id) FROM requirements)
               ORDER BY id"""
        ).fetchall()
    assert [row["test_type"] for row in types] == ["Positive", "Negative", "Edge"]


def test_requirement_submission_falls_back_when_ollama_is_unavailable(client, monkeypatch):
    def unavailable(_content, _requirement_id, **_options):
        raise LLMGenerationError("Ollama is not running.")

    monkeypatch.setattr(
        "routes.requirements.generate_test_cases_with_llm",
        unavailable,
    )
    response = client.post(
        "/requirements",
        data={
            "title": "Account registration",
            "content": "A user can register with a valid email address.",
        },
        follow_redirects=True,
    )

    assert response.status_code == 200
    assert b"Ollama unavailable; rule-based test cases were generated instead." in response.data
    with get_db() as db:
        types = db.execute(
            """SELECT test_type FROM test_cases
               WHERE requirement_id=(SELECT MAX(id) FROM requirements)
               ORDER BY id"""
        ).fetchall()
    assert [row["test_type"] for row in types] == ["Positive", "Negative", "Edge"]


def test_rule_based_provider_does_not_call_llm(client, monkeypatch):
    def unexpected_llm(*_args, **_kwargs):
        raise AssertionError("LLM should not be called.")

    monkeypatch.setattr(
        "routes.requirements.generate_test_cases_with_llm",
        unexpected_llm,
    )
    response = client.post(
        "/requirements",
        data={
            "title": "Rule-based requirement",
            "content": "A user can complete a safe action.",
            "llm_provider": "rule-based",
        },
        follow_redirects=True,
    )

    assert response.status_code == 200
    assert b"Requirement saved and 3 test ideas generated." in response.data


def test_text_upload_and_api_check_edit_validation(client):
    uploaded = client.post(
        "/requirements",
        data={"file": (io.BytesIO(b"The profile page shows the user's display name."), "profile.txt")},
        content_type="multipart/form-data",
    )
    assert uploaded.status_code == 302
    with get_db() as db:
        case_id = db.execute("SELECT MAX(id) FROM test_cases").fetchone()[0]
    invalid = client.post(
        "/test-cases/{}/edit".format(case_id),
        data={
            "scenario": "Check profile",
            "steps": "1. Open profile",
            "expected_result": "Name is shown",
            "test_type": "Positive",
            "http_method": "GET",
            "api_path": "/profile",
            "expected_status": "",
        },
        follow_redirects=True,
    )
    assert b"An API check needs all three" in invalid.data
    valid = client.post(
        "/test-cases/{}/edit".format(case_id),
        data={
            "scenario": "Check profile",
            "steps": "1. Open profile",
            "expected_result": "Name is shown",
            "test_type": "Positive",
            "http_method": "GET",
            "api_path": "/profile",
            "expected_status": "200",
        },
        follow_redirects=True,
    )
    assert b"Test case updated." in valid.data
    with get_db() as db:
        row = db.execute("SELECT http_method, api_path, expected_status FROM test_cases WHERE id=?",
                         (case_id,)).fetchone()
    assert tuple(row) == ("GET", "/profile", 200)


def test_unconfigured_case_is_not_counted_as_a_pass(client):
    with get_db() as db:
        case_id = db.execute(
            "SELECT id FROM test_cases WHERE api_path IS NULL ORDER BY id LIMIT 1"
        ).fetchone()[0]
    response = client.post(
        "/execution/run",
        data={"target_url": "http://127.0.0.1:5001", "case_ids": str(case_id)},
        follow_redirects=True,
    )
    assert b"0 passed, 0 failed, 1 not executable" in response.data
    with get_db() as db:
        assert db.execute("SELECT status FROM test_results").fetchone()[0] == "blocked"
        assert db.execute("SELECT COUNT(*) FROM defects").fetchone()[0] == 0


def test_configured_case_records_the_real_http_result():
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from threading import Thread

    from testing.pytest_runner import execute_api_cases

    class HealthHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200 if self.path == "/health" else 404)
            self.end_headers()

        def log_message(self, _format, *_args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), HealthHandler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        result = execute_api_cases(
            [{
                "id": 99,
                "case_key": "TG-INTEGRATION",
                "http_method": "GET",
                "api_path": "/health",
                "expected_status": 200,
            }],
            "http://127.0.0.1:{}".format(server.server_port),
        )
    finally:
        server.shutdown()
        thread.join(timeout=2)
        server.server_close()
    assert result[0]["status"] == "passed"
    assert result[0]["error_message"] is None


def test_all_main_pages_and_csv_exports_load(client):
    for path in (
        "/requirements", "/test-generator", "/test-cases", "/execution", "/defects", "/reports"
    ):
        assert client.get(path).status_code == 200
    assert client.get("/test-cases/export.csv").mimetype == "text/csv"
    assert client.get("/reports/export.csv").mimetype == "text/csv"


def test_quality_metrics_use_observed_assertions_and_exclude_blocked_coverage(client):
    with get_db() as db:
        db.execute("DELETE FROM defects")
        db.execute("DELETE FROM test_results")
        db.execute("DELETE FROM test_runs")
        case_count = db.execute("SELECT COUNT(*) FROM test_cases").fetchone()[0]
        cases = db.execute("SELECT id, case_key FROM test_cases ORDER BY id LIMIT 3").fetchall()
        run_id = db.execute(
            """INSERT INTO test_runs(run_type, target_url, status, completed_at, duration_seconds)
               VALUES ('pytest-api', 'http://localhost', 'failed', datetime('now'), 0.3)"""
        ).lastrowid
        result_ids = []
        for case, status in zip(cases, ("passed", "failed", "blocked")):
            result_ids.append(db.execute(
                """INSERT INTO test_results
                   (run_id, test_case_id, case_key, status, error_message, duration_seconds)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (run_id, case["id"], case["case_key"], status,
                 "Observed HTTP mismatch" if status == "failed" else None, 0.1),
            ).lastrowid)
        db.execute(
            """INSERT INTO defects(test_result_id, area, risk_level, summary)
               VALUES (?, 'Sample module', 'High', 'Observed HTTP mismatch')""",
            (result_ids[1],),
        )

    report = client.get("/reports")
    assert report.status_code == 200
    assert b"50.0% observed pass rate" in report.data
    expected_coverage = "{:.1f}%".format(200 / case_count).encode("ascii")
    assert expected_coverage in report.data
    assert b"Overall quality score" in report.data
    defects = client.get("/defects")
    assert b"Sample module" in defects.data
    assert b"High" in defects.data


def test_old_generator_url_redirects_to_new_one(client):
    response = client.get("/ai-test-generator")
    assert response.status_code == 301
    assert response.headers["Location"].endswith("/test-generator")


def test_csv_export_neutralises_spreadsheet_formulas(client):
    import csv

    client.post(
        "/requirements",
        data={"title": "CSV safety", "content": "A user can export test cases to a spreadsheet."},
    )
    with get_db() as db:
        case_id = db.execute("SELECT MAX(id) FROM test_cases").fetchone()[0]
    edited = client.post(
        "/test-cases/{}/edit".format(case_id),
        data={
            "scenario": "=HYPERLINK(\"http://example.com\",\"click\")",
            "steps": "+1. Open the page",
            "expected_result": "@SUM(1,1) is shown as text",
            "test_type": "Positive",
        },
        follow_redirects=True,
    )
    assert b"Test case updated." in edited.data
    rows = list(csv.reader(io.StringIO(client.get("/test-cases/export.csv").get_data(as_text=True))))
    row = next(r for r in rows if r[0] and r[2].endswith("click\")"))
    assert row[2].startswith("'=HYPERLINK(")
    assert row[3].startswith("'+1.")
    assert row[4].startswith("'@SUM")
