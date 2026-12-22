import pytest

from csv_safety import safe_cell, safe_row


@pytest.mark.parametrize("text", ["=1+1", "+cmd", "-2+3", "@SUM(A1)", "\tTabbed", "\rReturn"])
def test_formula_like_text_is_prefixed(text):
    assert safe_cell(text) == "'" + text


@pytest.mark.parametrize("value", ["Normal text", "", "Verify login", 42, 3.5, None])
def test_normal_values_are_unchanged(value):
    assert safe_cell(value) == value


def test_safe_row_cleans_every_cell():
    assert safe_row(("ok", "=bad", 200, None)) == ("ok", "'=bad", 200, None)
