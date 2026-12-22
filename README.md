# TestGenius

TestGenius is a local-first software testing workbench built with Flask, SQLite, PyTest, and Selenium. It turns requirement text into editable positive, negative, and edge-case test plans, runs HTTP status checks and simple browser checks against an application you point it at, records the real results, and summarizes observed failures.

**There is no machine learning in this project.** Test generation uses fixed templates, and defect risk labels use keyword rules. Nothing needs an API key. A test case that has no executable check is recorded as **not executable**, never as a pass.

## Features

- **Dashboard** with case totals, actual pass/fail results, observed defects, and recent activity.
- **Requirements:** type a user story or upload a UTF-8 `.txt` file (256 KB limit).
- **Test generator (rule-based):** creates one Positive, one Negative, and one Edge case per requirement from templates. These are test ideas, not verified tests. Edit or delete any case, and export all cases to CSV.
- **HTTP checks (PyTest):** give a case a method, a relative path, and an expected status, then run it against a target URL. The runner checks the status code only.
- **Guided testing assistant** (`/start`) and **Test Application** page: enter a website URL, TestGenius opens it in headless Chrome with Selenium, lists the forms and buttons it finds, generates browser-oriented cases, runs them, and saves screenshots.
- **Defect analysis:** failed results become defect records with a Low/Medium/High label chosen by simple keyword rules (for example "security" or "payment" gives High).
- **Quality reports:** a quality score calculated only from this workspace's results, charts, and CSV export.
- **Demo targets:** a sample web app at `/sample/application` (for browser checks) and `samples/demo_target.py` (for HTTP checks).
- SQLite storage that is created automatically. No execution results are pre-seeded.

## What the checks do and do not prove

| Check | What it verifies | Limits |
|---|---|---|
| HTTP (PyTest) | The response status code equals the expected value. | Says nothing about page content or business logic. |
| Browser (Selenium) | Simple heuristics, listed below. | These are **smoke checks**, not proof the feature is correct. |

Selenium pass rules:

- **Positive:** passes if the URL or page text changed after interacting, or if a submit button was found.
- **Negative:** passes if the URL stayed the same and the page text changed or contains a word such as "required", "invalid", "error", or "empty".
- **Edge:** passes if the page still has a URL and title after long or unusual input.

A failure is real evidence that something looked wrong. A pass only means these loose conditions held.

## Run in VS Code (Windows)

1. Open this project folder in VS Code.
2. Open **Terminal → New Terminal** and create and activate a virtual environment:

   ```powershell
   py -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

   If PowerShell blocks activation, use `.\.venv\Scripts\python.exe` in place of `python` below.
3. Install dependencies:

   ```powershell
   python -m pip install -r requirements.txt
   ```
4. Start the app:

   ```powershell
   python app.py
   ```
5. Open <http://127.0.0.1:5000>. A local `testgenius.db` is created automatically with one sample requirement and three generated plans.

The browser features (guided assistant, Test Application, Selenium runs) need **Google Chrome** installed. Selenium 4 normally downloads a matching driver automatically. The rest of the app works without Chrome.

### Try the HTTP-check demo

1. In a second terminal, start the example target:

   ```powershell
   .\.venv\Scripts\python.exe samples\demo_target.py
   ```
2. In TestGenius, open **Test cases**. The sample positive case checks `GET /health` for status `200`.
3. Open **Test execution**, set the target URL to `http://127.0.0.1:5001`, select that case, and run it with PyTest.
4. See the result on the dashboard and in Quality reports. If the target's response changes, you get a real failure and a defect record.

### Try the browser demo

Open **Test Application** and connect the built-in sample, `http://127.0.0.1:5000/sample/application` (a small login and search page). Generate cases, then run the Selenium suite from **Test execution**.

## Tests

```powershell
python -m pytest tests
```

The tests use a temporary SQLite database and do not touch your data. They cover the pages, requirement and case workflows, HTTP check validation, the rule-based generator and risk labels, and CSV export safety. They do not cover the Selenium paths.

## Security notes

This is a local learning project. **Do not deploy it to the internet as it is.**

- There is no login and no CSRF protection.
- The server makes requests to, and browses, any URL a user enters. On a shared network this could be used to reach internal addresses.
- Headless Chrome runs with `--no-sandbox`.
- CSV exports prefix cells that start with `=`, `+`, `-`, or `@` with an apostrophe, so spreadsheets do not run exported text as formulas.

## Docker

```powershell
docker build -t testgenius .
docker run --rm -p 127.0.0.1:5000:5000 -v testgenius-data:/data testgenius
```

Open <http://127.0.0.1:5000>. Publishing the port on `127.0.0.1` only (as above) keeps the app off your network. The image does **not** include Chrome, so the browser features will report that no driver is available. Requirements, test cases, HTTP checks, defects, and reports all work. The Flask development server is meant for local demonstration, not production.

## Project layout

```
app.py              application factory
routes/             Flask blueprints (dashboard, requirements, test cases, execution, wizard, defects, reports)
rules/              rule-based test generator and defect risk labels
testing/            PyTest HTTP runner and Selenium helpers
database/           SQLite setup
csv_safety.py       CSV formula-injection protection
templates/ static/  UI
samples/            demo target app and sample data
tests/              PyTest suite
```

## Data and configuration

- SQLite file: `testgenius.db` in the project root. Override with `TESTGENIUS_DATABASE`.
- Bind address: `TESTGENIUS_HOST` (default is localhost).
- Tables: `requirements`, `test_cases`, `test_runs`, `test_results`, `defects`, `sut_applications`, and `test_sessions`.
- Uploaded requirement text is stored in the local database and never executed.
- Only failures create defect records.
- Screenshots from browser runs are saved in `static/screenshots/` and are not committed to git.
