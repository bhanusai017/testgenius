import os

from flask import Blueprint, flash, redirect, render_template, request, url_for
from werkzeug.utils import secure_filename

from rules.test_generator import (
    LLMGenerationError,
    generate_test_cases,
    generate_test_cases_with_llm,
)
from database.database import get_db


requirements_bp = Blueprint("requirements", __name__)
ALLOWED_EXTENSIONS = {".txt"}


@requirements_bp.get("/requirements")
@requirements_bp.get("/test-generator", endpoint="generator")
def requirements():
    with get_db() as db:
        rows = db.execute(
            """SELECT r.*, COUNT(DISTINCT tc.id) AS case_count,
               COUNT(DISTINCT CASE WHEN tr.status IN ('passed', 'failed')
                    THEN tr.test_case_id END) AS executed_case_count,
               SUM(CASE WHEN tr.status='failed' THEN 1 ELSE 0 END) AS failed_results
               FROM requirements r
               LEFT JOIN test_cases tc ON tc.requirement_id = r.id
               LEFT JOIN test_results tr ON tr.test_case_id = tc.id
               GROUP BY r.id ORDER BY r.id DESC"""
        ).fetchall()
    requirements = []
    for row in rows:
        item = dict(row)
        item["coverage"] = (
            round(item["executed_case_count"] * 100 / item["case_count"])
            if item["case_count"] else 0
        )
        item["status"] = (
            "Covered" if item["case_count"] and item["coverage"] == 100
            else "In progress" if item["coverage"]
            else "Ready" if item["case_count"] else "Needs test cases"
        )
        requirements.append(item)
    return render_template("requirements.html", requirements=requirements)


@requirements_bp.get("/ai-test-generator")
def legacy_generator_url():
    """Old bookmark: the generator is rule-based, so the URL no longer says AI."""
    return redirect(url_for("requirements.generator"), code=301)


@requirements_bp.post("/requirements")
def create_requirement():
    title = request.form.get("title", "").strip()
    content = request.form.get("content", "").strip()
    upload = request.files.get("file")
    llm_provider = request.form.get("llm_provider", "ollama").strip()
    llm_endpoint = request.form.get("llm_endpoint", "").strip()
    llm_model = request.form.get("llm_model", "").strip()
    llm_api_key = request.form.get("llm_api_key", "").strip()
    if upload and upload.filename:
        extension = os.path.splitext(secure_filename(upload.filename))[1].lower()
        if extension not in ALLOWED_EXTENSIONS:
            flash("Upload a plain-text .txt requirements file.", "error")
            return redirect(url_for("requirements.requirements"))
        try:
            content = upload.read(256 * 1024 + 1).decode("utf-8-sig").strip()
        except UnicodeDecodeError:
            flash("The requirements file must be encoded as UTF-8 text.", "error")
            return redirect(url_for("requirements.requirements"))
        if len(content) > 256 * 1024:
            flash("Requirements files must be smaller than 256 KB.", "error")
            return redirect(url_for("requirements.requirements"))
        if not title:
            title = secure_filename(upload.filename) or "Uploaded requirement"
    if not content:
        flash("Enter a requirement or choose a non-empty .txt file.", "error")
        return redirect(url_for("requirements.requirements"))
    if not title:
        title = content.splitlines()[0][:120]

    with get_db() as db:
        cursor = db.execute(
            "INSERT INTO requirements(title, content) VALUES (?, ?)", (title[:120], content)
        )
        requirement_id = cursor.lastrowid
        if llm_provider == "rule-based":
            cases = generate_test_cases(content, requirement_id)
        else:
            try:
                cases = generate_test_cases_with_llm(
                    content,
                    requirement_id,
                    provider=llm_provider,
                    endpoint=llm_endpoint or None,
                    model=llm_model or None,
                    api_key=llm_api_key or None,
                )
            except LLMGenerationError as error:
                cases = generate_test_cases(content, requirement_id)
                provider_name = {
                    "ollama": "Ollama",
                    "openai-compatible": "OpenAI-compatible LLM",
                }.get(llm_provider, llm_provider)
                flash(
                    "{} unavailable; rule-based test cases were generated instead. "
                    "{}".format(provider_name, error),
                    "error",
                )
        db.executemany(
            """INSERT INTO test_cases
               (requirement_id, case_key, scenario, steps, expected_result, test_type)
               VALUES (:requirement_id, :case_key, :scenario, :steps, :expected_result, :test_type)""",
            cases,
        )
    flash("Requirement saved and {} test ideas generated.".format(len(cases)), "success")
    return redirect(url_for("test_cases.test_cases"))
