import os
import sqlite3
from contextlib import contextmanager


PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_DATABASE = os.path.join(PROJECT_ROOT, "testgenius.db")


def get_db_path():
    return os.environ.get("TESTGENIUS_DATABASE", DEFAULT_DATABASE)


@contextmanager
def get_db():
    connection = sqlite3.connect(get_db_path())
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def init_db(path=None):
    database_path = path or get_db_path()
    os.makedirs(os.path.dirname(os.path.abspath(database_path)), exist_ok=True)
    connection = sqlite3.connect(database_path)
    connection.execute("PRAGMA foreign_keys = ON")
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS requirements (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            content TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        );
        CREATE TABLE IF NOT EXISTS test_cases (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            requirement_id INTEGER NOT NULL REFERENCES requirements(id) ON DELETE CASCADE,
            case_key TEXT NOT NULL UNIQUE,
            scenario TEXT NOT NULL,
            steps TEXT NOT NULL,
            expected_result TEXT NOT NULL,
            test_type TEXT NOT NULL,
            http_method TEXT,
            api_path TEXT,
            expected_status INTEGER,
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        );
        CREATE TABLE IF NOT EXISTS test_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_type TEXT NOT NULL DEFAULT 'pytest-api',
            target_url TEXT,
            status TEXT NOT NULL DEFAULT 'running',
            started_at TEXT NOT NULL DEFAULT (datetime('now')),
            completed_at TEXT,
            duration_seconds REAL
        );
        CREATE TABLE IF NOT EXISTS test_results (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id INTEGER NOT NULL REFERENCES test_runs(id) ON DELETE CASCADE,
            test_case_id INTEGER REFERENCES test_cases(id) ON DELETE SET NULL,
            case_key TEXT NOT NULL,
            status TEXT NOT NULL,
            error_message TEXT,
            duration_seconds REAL NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        );
        CREATE TABLE IF NOT EXISTS defects (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            test_result_id INTEGER NOT NULL UNIQUE REFERENCES test_results(id) ON DELETE CASCADE,
            area TEXT NOT NULL,
            risk_level TEXT NOT NULL,
            summary TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        );
        CREATE TABLE IF NOT EXISTS sut_applications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            url TEXT NOT NULL,
            description TEXT,
            testable_features TEXT,
            is_sample INTEGER NOT NULL DEFAULT 0,
            analysis_json TEXT,
            last_analyzed_at TEXT,
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        );
        CREATE TABLE IF NOT EXISTS test_sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            application_id INTEGER REFERENCES sut_applications(id) ON DELETE SET NULL,
            name TEXT NOT NULL,
            target_url TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'ready',
            started_at TEXT NOT NULL DEFAULT (datetime('now')),
            completed_at TEXT,
            duration_seconds REAL,
            quality_score REAL
        );
        """
    )
    # Keep databases created by earlier TestGenius versions usable.
    columns = {row[1] for row in connection.execute("PRAGMA table_info(test_cases)")}
    for name, sql_type in (
        ("http_method", "TEXT"),
        ("api_path", "TEXT"),
        ("expected_status", "INTEGER"),
        ("preconditions", "TEXT"),
        ("test_data", "TEXT"),
        ("priority", "TEXT"),
        ("target_element", "TEXT"),
        ("selector_type", "TEXT"),
        ("selector_value", "TEXT"),
    ):
        if name not in columns:
            connection.execute("ALTER TABLE test_cases ADD COLUMN {} {}".format(name, sql_type))
    result_columns = {row[1] for row in connection.execute("PRAGMA table_info(test_results)")}
    for name, sql_type in (
        ("actual_result", "TEXT"),
        ("screenshot_path", "TEXT"),
    ):
        if name not in result_columns:
            connection.execute("ALTER TABLE test_results ADD COLUMN {} {}".format(name, sql_type))
    run_columns = {row[1] for row in connection.execute("PRAGMA table_info(test_runs)")}
    if "session_id" not in run_columns:
        connection.execute("ALTER TABLE test_runs ADD COLUMN session_id INTEGER")
    if connection.execute("SELECT COUNT(*) FROM requirements").fetchone()[0] == 0:
        from rules.test_generator import generate_test_cases

        sample = (
            "The service provides a health-check endpoint that returns HTTP 200 "
            "when the service is available."
        )
        cursor = connection.execute(
            "INSERT INTO requirements(title, content) VALUES (?, ?)",
            ("Sample: service health check", sample),
        )
        sample_cases = generate_test_cases(sample, cursor.lastrowid)
        for case in sample_cases:
            case.update({"http_method": None, "api_path": None, "expected_status": None})
        sample_cases[0].update(
            {"http_method": "GET", "api_path": "/health", "expected_status": 200}
        )
        connection.executemany(
            """INSERT INTO test_cases
               (requirement_id, case_key, scenario, steps, expected_result, test_type,
                http_method, api_path, expected_status)
               VALUES (:requirement_id, :case_key, :scenario, :steps, :expected_result, :test_type,
                       :http_method, :api_path, :expected_status)""",
            sample_cases,
        )
    connection.commit()
    connection.close()
