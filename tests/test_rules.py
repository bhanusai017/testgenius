"""Unit tests for test generation and defect risk labels."""
import json

import pytest

from rules.defect_risk import assess_failure, model_status, train_model
from rules.test_generator import (
    LLMGenerationError,
    generate_test_cases,
    generate_test_cases_with_llm,
)


def test_generator_creates_positive_negative_and_edge_plans():
    cases = generate_test_cases("A member can reset an account password.", 1)
    assert [case["test_type"] for case in cases] == ["Positive", "Negative", "Edge"]
    assert all(case["steps"] and case["expected_result"] for case in cases)


def test_generator_returns_nothing_for_empty_requirement():
    assert generate_test_cases("   \n ", 1) == []


def test_generator_case_keys_are_unique_and_linked_to_requirement():
    cases = generate_test_cases("The system should export a report.", 7)
    assert len({case["case_key"] for case in cases}) == 3
    assert all(case["requirement_id"] == 7 for case in cases)


def test_generator_strips_boilerplate_prefix_from_scenarios():
    cases = generate_test_cases("The system should lock the account after five failed logins.", 1)
    assert "lock the account after five failed logins" in cases[0]["scenario"]
    assert "the system should" not in cases[0]["scenario"].lower()


def test_generator_numbers_steps_and_caps_them_at_eight():
    story = " ".join("Step number {}.".format(i) for i in range(12))
    steps = generate_test_cases(story, 1)[0]["steps"].splitlines()
    assert len(steps) == 8
    assert steps[0].startswith("1 ")


def test_ollama_generator_parses_structured_test_cases(monkeypatch):
    response = {
        "test_cases": [
            {"test_type": "Positive", "scenario": "Valid login", "steps": "Open login", "expected_result": "Login succeeds"},
            {"test_type": "Negative", "scenario": "Invalid login", "steps": "Use bad password", "expected_result": "Login rejected"},
            {"test_type": "Edge", "scenario": "Boundary login", "steps": "Use maximum length", "expected_result": "Handled safely"},
        ]
    }
    monkeypatch.setattr(
        "rules.test_generator._ollama_chat",
        lambda _prompt, **_options: json.dumps(response),
    )

    cases = generate_test_cases_with_llm("Users can log in.", 42)

    assert [case["test_type"] for case in cases] == ["Positive", "Negative", "Edge"]
    assert all(case["requirement_id"] == 42 for case in cases)
    assert all(case["case_key"].startswith("LLM-") for case in cases)


def test_ollama_generator_rejects_incomplete_response(monkeypatch):
    monkeypatch.setattr(
        "rules.test_generator._ollama_chat",
        lambda _prompt, **_options: json.dumps({"test_cases": [
            {"test_type": "Positive", "scenario": "Valid", "steps": "Do it", "expected_result": "Works"}
        ]}),
    )

    with pytest.raises(LLMGenerationError):
        generate_test_cases_with_llm("A feature.", 1)


def test_openai_compatible_generator_uses_selected_provider(monkeypatch):
    response = {
        "test_cases": [
            {"test_type": "Positive", "scenario": "Valid", "steps": "Do valid action", "expected_result": "Works"},
            {"test_type": "Negative", "scenario": "Invalid", "steps": "Do invalid action", "expected_result": "Rejected"},
            {"test_type": "Edge", "scenario": "Boundary", "steps": "Use boundary value", "expected_result": "Handled"},
        ]
    }
    monkeypatch.setattr(
        "rules.test_generator._openai_compatible_chat",
        lambda _prompt, **_options: json.dumps(response),
    )

    cases = generate_test_cases_with_llm(
        "A feature.",
        9,
        provider="openai-compatible",
        endpoint="http://localhost:1234/v1/chat/completions",
        model="my-model",
        api_key="secret",
    )

    assert [case["test_type"] for case in cases] == ["Positive", "Negative", "Edge"]
    assert all(case["requirement_id"] == 9 for case in cases)


@pytest.mark.parametrize(
    "scenario, error, test_type, expected",
    [
        ("Password reset", "security check failed", "Negative", "High"),
        ("Checkout", "payment gateway crash", "Positive", "High"),
        ("Search", "request timeout", "Positive", "Medium"),
        ("Login", "", "Negative", "Medium"),
        ("Profile", "wrong text shown", "Positive", "Low"),
    ],
)
def test_defect_risk_uses_observed_failure_text(scenario, error, test_type, expected):
    assert assess_failure(scenario, error, test_type)["risk_level"] == expected


def test_defect_risk_handles_missing_text():
    result = assess_failure(None, None, "Positive")
    assert result == {"area": "Uncategorized test", "risk_level": "Low"}


def test_no_ml_model_is_claimed_or_trained():
    assert model_status()["trained"] is False
    with pytest.raises(ValueError):
        train_model([])
