import json
import os
import tempfile

import pytest


_TEST_MODULE = r'''
import json
import os
import urllib.error
import urllib.parse
import urllib.request

import pytest

with open(os.environ["TESTGENIUS_CASES"], encoding="utf-8") as source:
    CASES = json.load(source)

@pytest.mark.parametrize("case", CASES, ids=[item["case_key"] for item in CASES])
def test_http_status_contract(case):
    url = urllib.parse.urljoin(
        os.environ["TESTGENIUS_TARGET"].rstrip("/") + "/",
        case["api_path"].lstrip("/"),
    )
    request = urllib.request.Request(url, method=case["http_method"])
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            actual_status = response.status
    except urllib.error.HTTPError as error:
        actual_status = error.code
    assert actual_status == case["expected_status"], (
        "Expected HTTP {}, received HTTP {}".format(case["expected_status"], actual_status)
    )
'''


class _ResultPlugin:
    def __init__(self):
        self.results = {}

    def pytest_runtest_logreport(self, report):
        if report.when not in ("call", "setup") or report.outcome == "passed" and report.when == "setup":
            return
        marker = report.nodeid.rsplit("[", 1)[-1].rstrip("]")
        result = self.results.setdefault(
            marker, {"status": "passed", "error_message": None, "duration_seconds": 0.0}
        )
        result["duration_seconds"] += report.duration
        if report.failed:
            result["status"] = "failed"
            result["error_message"] = report.longreprtext[-2000:] if report.longreprtext else "PyTest failed."
        elif report.skipped:
            result["status"] = "blocked"
            result["error_message"] = "PyTest skipped this case."


def execute_api_cases(cases, target_url):
    """Run only explicitly configured HTTP status checks through PyTest."""
    configured = []
    results = []
    for case in cases:
        if not case.get("http_method") or not case.get("api_path") or not case.get("expected_status"):
            results.append({
                "test_case_id": case["id"],
                "case_key": case["case_key"],
                "status": "blocked",
                "error_message": "No executable API check configured. Set method, path, and expected status.",
                "duration_seconds": 0.0,
            })
        else:
            configured.append(case)

    if not configured:
        return results

    with tempfile.TemporaryDirectory(prefix="testgenius-") as directory:
        data_file = os.path.join(directory, "cases.json")
        module_file = os.path.join(directory, "test_api_cases.py")
        with open(data_file, "w", encoding="utf-8") as output:
            json.dump(configured, output)
        with open(module_file, "w", encoding="utf-8") as output:
            output.write(_TEST_MODULE)
        old_cases = os.environ.get("TESTGENIUS_CASES")
        old_target = os.environ.get("TESTGENIUS_TARGET")
        os.environ["TESTGENIUS_CASES"] = data_file
        os.environ["TESTGENIUS_TARGET"] = target_url
        plugin = _ResultPlugin()
        try:
            pytest.main(["-q", "-p", "no:cacheprovider", module_file], plugins=[plugin])
        finally:
            if old_cases is None:
                os.environ.pop("TESTGENIUS_CASES", None)
            else:
                os.environ["TESTGENIUS_CASES"] = old_cases
            if old_target is None:
                os.environ.pop("TESTGENIUS_TARGET", None)
            else:
                os.environ["TESTGENIUS_TARGET"] = old_target

        for case in configured:
            result = plugin.results.get(case["case_key"], {
                "status": "failed",
                "error_message": "PyTest did not produce a result for this case.",
                "duration_seconds": 0.0,
            })
            results.append({
                "test_case_id": case["id"],
                "case_key": case["case_key"],
                **result,
            })
    return results
