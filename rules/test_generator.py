import re
from uuid import uuid4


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
