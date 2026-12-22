# TestGenius

TestGenius is a local-first software testing workbench built with Flask, SQLite, PyTest, and Selenium. It turns written requirements into editable test cases, runs checks against a target application, records the actual results, and summarizes observed failures.

The project can generate test cases from a requirement prompt with Ollama or any OpenAI-compatible LLM endpoint. It also offers a built-in rule-based generator. If the selected LLM is unavailable, TestGenius explicitly falls back to fixed templates.

## What the project does

- Converts requirements into Positive, Negative, and Edge test plans.
- Lets users select Ollama, an OpenAI-compatible endpoint, or the rule-based generator.
- Supports custom model names, endpoint URLs, and optional API keys.
- Validates LLM-generated JSON before saving test cases.
- Falls back to rule-based generation if the selected LLM is unavailable or returns invalid output.
- Lets users edit, delete, and export test cases to CSV.
- Runs HTTP status checks against a target URL with PyTest.
- Uses Selenium to analyze web pages and run simple browser smoke checks.
- Records passed, failed, blocked, and error results in SQLite.
- Creates defect records for failures and assigns Low, Medium, or High risk labels.
- Displays test coverage, recent activity, quality scores, charts, and reports.
- Includes a built-in demo application and a sample HTTP target.

## How testing works

### HTTP checks

Each test case can have an HTTP method, relative path, and expected status code. PyTest sends a request to the target URL and compares the response status.

This check verifies only the status code. It does not verify page content or business logic.

### Browser checks

Selenium opens the application in headless Chrome, detects visible forms and buttons, and runs simple smoke checks.

- **Positive:** passes when the URL or page text changes, or a submit button is found.
- **Negative:** passes when the page stays at the same URL and validation text appears or the page changes.
- **Edge:** passes when the application remains reachable after unusual or long input.

These checks are intentionally limited. A pass means the loose browser condition was met, not that the feature is fully correct.

## Running the project

This project is designed for Windows and VS Code.

1. Create and activate a virtual environment:

   ```powershell
   py -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

2. Install dependencies:

   ```powershell
   python -m pip install -r requirements.txt
   ```

3. Start the application:

   ```powershell
   python app.py
   ```

4. Open <http://127.0.0.1:5000>.

A local `testgenius.db` database is created automatically. Google Chrome is required for Selenium browser features; the rest of the application works without Chrome.

### Select an LLM

The Test Generator and guided wizard let you choose:

- **Ollama (local):** use a model installed through Ollama.
- **OpenAI-compatible endpoint:** use LM Studio, vLLM, LocalAI, OpenAI, or another service exposing `/v1/chat/completions`.
- **Rule-based:** use fixed templates without an LLM.

You can enter the model name, endpoint, and optional API key in the form. API keys are sent only for that request and are not stored.

### Use local Ollama generation

Install Ollama, start it, and download a model:

```powershell
ollama pull llama3.2
ollama serve
```

TestGenius uses `http://127.0.0.1:11434` and the `llama3.2` model by default. Override them in the form or with:

- `OLLAMA_URL`: Ollama server URL, for example `http://127.0.0.1:11434`
- `OLLAMA_MODEL`: installed model name
- `OLLAMA_TIMEOUT` or `LLM_TIMEOUT`: request timeout in seconds

OpenAI-compatible defaults can be set with `OPENAI_COMPATIBLE_URL`, `OPENAI_COMPATIBLE_MODEL`, and `OPENAI_COMPATIBLE_API_KEY`.

If the selected LLM is not running or returns an invalid response, TestGenius displays a warning and uses the rule-based generator.

## Try the demos

### HTTP demo

In one terminal, start the sample target:

```powershell
.\.venv\Scripts\python.exe samples\demo_target.py
```

Then open TestGenius at <http://127.0.0.1:5000>, select the sample `GET /health` case, set the target URL to `http://127.0.0.1:5001`, and run it from **Test execution**.

### Browser demo

Open **Test Application**, connect the built-in sample at `http://127.0.0.1:5000/sample/application`, generate test cases, and run them from **Test execution**.

## Tests

```powershell
python -m pytest tests
```

The tests use a temporary SQLite database and cover application routes, requirement and test-case workflows, HTTP validation, rule-based generation, defect risk labels, and CSV export safety.

## Docker

```powershell
docker build -t testgenius .
docker run --rm -p 127.0.0.1:5000:5000 -v testgenius-data:/data testgenius
```

The Docker image does not include Chrome, so browser features are unavailable in the container.

## Project structure

```text
app.py              Flask application factory
routes/             Application blueprints
rules/              Test generation and defect risk rules
testing/            PyTest and Selenium runners
database/           SQLite setup
templates/          HTML templates
static/             CSS and JavaScript
samples/            Demo target and sample data
tests/              PyTest suite
```

## Configuration

- `TESTGENIUS_DATABASE`: override the SQLite database path.
- `TESTGENIUS_HOST`: override the Flask bind address.
- `TESTGENIUS_SECRET_KEY`: set a persistent Flask secret key.

## Security and limitations

This is a local learning project and should not be deployed publicly as-is.

- There is no login or CSRF protection.
- User-entered URLs can reach internal addresses on a shared network.
- Headless Chrome uses `--no-sandbox`.
- Browser checks are smoke checks, not proof of complete correctness.
- CSV exports protect spreadsheet cells against formula injection.

## Built with

Python, Flask, SQLite, PyTest, Selenium, Ollama, HTML, CSS, and JavaScript
