import os

from flask import Flask, render_template

from database.database import get_db, init_db
from routes.dashboard import dashboard_bp
from routes.defects import defects_bp
from routes.execution import execution_bp
from routes.reports import reports_bp
from routes.requirements import requirements_bp
from routes.test_cases import test_cases_bp
from routes.test_application import test_application_bp
from routes.wizard import wizard_bp


def create_app():
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=os.environ.get("TESTGENIUS_SECRET_KEY") or os.urandom(32),
        MAX_CONTENT_LENGTH=1024 * 1024,
        DATABASE="",
    )
    init_db(app.config["DATABASE"] or None)

    app.register_blueprint(dashboard_bp)
    app.register_blueprint(requirements_bp)
    app.register_blueprint(test_cases_bp)
    app.register_blueprint(execution_bp)
    app.register_blueprint(defects_bp)
    app.register_blueprint(reports_bp)
    app.register_blueprint(test_application_bp)
    app.register_blueprint(wizard_bp)

    @app.context_processor
    def workspace_status():
        with get_db() as db:
            count = db.execute("SELECT COUNT(*) FROM defects").fetchone()[0]
        return {"global_defect_count": count}

    @app.errorhandler(413)
    def file_too_large(_error):
        return render_template(
            "error.html", message="The uploaded request exceeds the 1 MB limit."
        ), 413

    @app.errorhandler(404)
    def not_found(_error):
        return render_template("error.html", message="The requested page was not found."), 404

    return app


app = create_app()


if __name__ == "__main__":
    app.run(host=os.environ.get("TESTGENIUS_HOST", "127.0.0.1"), debug=False)
