"""Rule-based risk labels for observed test failures. No ML model is used or claimed."""


def assess_failure(scenario, error_message, test_type):
    text = "{} {}".format(scenario or "", error_message or "").lower()
    if any(word in text for word in ("security", "unauthorized", "data loss", "payment", "crash")):
        risk = "High"
    elif test_type == "Negative" or any(word in text for word in ("timeout", "server", "exception")):
        risk = "Medium"
    else:
        risk = "Low"
    area = (scenario or "Uncategorized test").split(":")[0][:100]
    return {"area": area, "risk_level": risk}


def model_status():
    return {
        "trained": False,
        "message": "No labeled defect dataset is available. ML training and predictions are disabled.",
    }


def train_model(_rows):
    """A real classifier needs labeled examples; refuse to produce synthetic predictions."""
    raise ValueError("Provide a labeled defect dataset with enough examples before training.")
