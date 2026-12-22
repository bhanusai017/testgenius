import json
import os
import re
import urllib.error
import urllib.request
from uuid import uuid4


class LLMGenerationError(RuntimeError):
    """Raised when the configured local LLM cannot produce valid test cases."""


def _steps_for(text):
    """Split a user story into actionable steps without inventing system behavior."""
    pieces = re.split(r"(?<=[.!?])\s+|\n+", text.strip())
    steps = [piece.strip(" \t-*") for piece in pieces if piece.strip(" \t-*")]
    return steps[:8] or [text.strip()]


def generate_test_cases(requirement, requirement_id):
    """Generate transparent, rule-based test ideas; these are plans, not test results."""
    normalized = requirement.strip()
    if not normalized:
        return []
    title = normalized.splitlines()[0][:120].strip()
    steps = _steps_for(normalized)
    subject = re.sub(r"^(as a .+?,\s*)?(i want to|i need to|the system should|user can)\s*",
                     "", title, flags=re.IGNORECASE).rstrip(".")
    subject = subject or title
    cases = []
    templates = [
        ("Positive", "Verify the requirement is satisfied: {}".format(subject),
         "Given valid input and any stated preconditions, perform the requested action. "
         "Confirm the stated outcome: {}".format(subject)),
        ("Negative", "Verify invalid or unauthorized input is handled safely for: {}".format(subject),
         "Attempt the action with invalid, missing, or unauthorized input. "
         "Confirm the system rejects it safely and does not report success."),
        ("Edge", "Check boundary and repeated-use behavior for: {}".format(subject),
         "Repeat the action at applicable input boundaries and under an empty or maximum-size value. "
         "Confirm the behavior remains consistent with the requirement."),
    ]
    for test_type, scenario, expected in templates:
        cases.append({
            "requirement_id": requirement_id,
            "case_key": "TG-{}".format(uuid4().hex[:8].upper()),
            "scenario": scenario,
            "steps": "\n".join("{} . {}".format(index + 1, step) for index, step in enumerate(steps)),
            "expected_result": expected,
            "test_type": test_type,
        })
    return cases


def _ollama_chat(prompt, model=None, endpoint=None, timeout=None):
    model = model or os.environ.get("OLLAMA_MODEL", "llama3.2")
    endpoint = endpoint or os.environ.get(
        "OLLAMA_URL", "http://127.0.0.1:11434"
    )
    endpoint = endpoint.rstrip("/")
    if not endpoint.endswith("/api/chat"):
        endpoint += "/api/chat"
    try:
        timeout = timeout or float(
            os.environ.get("OLLAMA_TIMEOUT")
            or os.environ.get("LLM_TIMEOUT", "60")
        )
    except ValueError as error:
        raise LLMGenerationError("OLLAMA_TIMEOUT must be a number.") from error
    payload = {
        "model": model,
        "stream": False,
        "format": "json",
        "messages": [
            {
                "role": "system",
                "content": (
                    "You create software test cases. Return only a JSON object with "
                    "a 'test_cases' array. Generate exactly three cases with "
                    "test_type values Positive, Negative, and Edge. Each case must "
                    "contain scenario, steps, expected_result, and test_type. "
                    "Steps must be a string with one action per line."
                ),
            },
            {"role": "user", "content": prompt},
        ],
        "options": {"temperature": 0.2},
    }
    request = urllib.request.Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            result = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, OSError, TimeoutError, json.JSONDecodeError) as error:
        raise LLMGenerationError(
            "Ollama could not generate test cases: {}".format(error)
        ) from error
    if not isinstance(result, dict):
        raise LLMGenerationError("Ollama returned an invalid response object.")
    message = result.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if not isinstance(content, str) or not content.strip():
        raise LLMGenerationError("Ollama returned an empty test-case response.")
    return content


def _openai_compatible_chat(prompt, model=None, endpoint=None, api_key=None,
                            timeout=None):
    model = model or os.environ.get("OPENAI_COMPATIBLE_MODEL", "local-model")
    endpoint = endpoint or os.environ.get(
        "OPENAI_COMPATIBLE_URL",
        "http://127.0.0.1:1234/v1/chat/completions",
    )
    api_key = api_key or os.environ.get("OPENAI_COMPATIBLE_API_KEY", "")
    try:
        timeout = timeout or float(os.environ.get("LLM_TIMEOUT", "60"))
    except ValueError as error:
        raise LLMGenerationError("LLM_TIMEOUT must be a number.") from error
    payload = {
        "model": model,
        "temperature": 0.2,
        "messages": [
            {
                "role": "system",
                "content": (
                    "You create software test cases. Return only a JSON object with "
                    "a 'test_cases' array. Generate exactly three cases with "
                    "test_type values Positive, Negative, and Edge. Each case must "
                    "contain scenario, steps, expected_result, and test_type."
                ),
            },
            {"role": "user", "content": prompt},
        ],
    }
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = "Bearer {}".format(api_key)
    request = urllib.request.Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            result = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, OSError, TimeoutError, json.JSONDecodeError) as error:
        raise LLMGenerationError(
            "OpenAI-compatible LLM could not generate test cases: {}".format(error)
        ) from error
    if not isinstance(result, dict):
        raise LLMGenerationError("The LLM returned an invalid response object.")
    choices = result.get("choices")
    if not isinstance(choices, list) or not choices:
        raise LLMGenerationError("The LLM returned no completion choices.")
    message = choices[0].get("message") if isinstance(choices[0], dict) else None
    content = message.get("content") if isinstance(message, dict) else None
    if not isinstance(content, str) or not content.strip():
        raise LLMGenerationError("The LLM returned an empty test-case response.")
    return content


def _parse_llm_cases(content, requirement_id):
    try:
        payload = json.loads(content)
    except json.JSONDecodeError as error:
        raise LLMGenerationError("The LLM returned invalid JSON.") from error

    raw_cases = payload.get("test_cases") if isinstance(payload, dict) else payload
    if not isinstance(raw_cases, list):
        raise LLMGenerationError("The LLM response must contain a test_cases array.")

    cases = []
    seen_types = set()
    for raw_case in raw_cases:
        if not isinstance(raw_case, dict):
            raise LLMGenerationError("Every generated test case must be an object.")
        test_type = raw_case.get("test_type")
        scenario = raw_case.get("scenario")
        steps = raw_case.get("steps")
        expected_result = raw_case.get("expected_result")
        if test_type not in ("Positive", "Negative", "Edge"):
            raise LLMGenerationError("The LLM returned an unsupported test type.")
        if test_type in seen_types:
            raise LLMGenerationError("The LLM returned duplicate test types.")
        if not all(isinstance(value, str) and value.strip()
                   for value in (scenario, steps, expected_result)):
            raise LLMGenerationError("The LLM returned incomplete test-case fields.")
        seen_types.add(test_type)
        cases.append({
            "requirement_id": requirement_id,
            "case_key": "LLM-{}".format(uuid4().hex[:8].upper()),
            "scenario": scenario.strip(),
            "steps": steps.strip(),
            "expected_result": expected_result.strip(),
            "test_type": test_type,
        })

    if seen_types != {"Positive", "Negative", "Edge"}:
        raise LLMGenerationError(
            "The LLM must return Positive, Negative, and Edge test cases."
        )
    return cases


def generate_test_cases_with_llm(requirement, requirement_id, provider="ollama",
                                 endpoint=None, model=None, api_key=None,
                                 timeout=None):
    """Generate test cases through the selected LLM provider."""
    normalized = requirement.strip()
    if not normalized:
        return []
    prompt = (
        "Create test cases from this requirement or prompt:\n\n"
        + normalized
    )
    if provider == "ollama":
        content = _ollama_chat(
            prompt, model=model, endpoint=endpoint, timeout=timeout
        )
    elif provider == "openai-compatible":
        content = _openai_compatible_chat(
            prompt,
            model=model,
            endpoint=endpoint,
            api_key=api_key,
            timeout=timeout,
        )
    else:
        raise LLMGenerationError(
            "Unsupported LLM provider: {}".format(provider)
        )
    return _parse_llm_cases(content, requirement_id)
