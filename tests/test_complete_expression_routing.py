import pytest

from core.tool_router import ToolRouter


@pytest.mark.parametrize("text,expression", [
    ("(2+3)*4", "(2+3)*4"),
    ("(۲ + ۳) × ۴ چند میشه؟", "(2+3)*4"),
    ("۱۲٫۵ + ۲٫۵", "12.5+2.5"),
    ("۲۰ // ۳", "20//3"),
    ("2+3*", "2+3*"),
    ("2 3+4", "2 3+4"),
    ("−۳ + ۵", "-3+5"),
    ("دوازده\tبه علاوه\nهشت", "12+8"),
    ("۲۵ ضربدر ۴ چند میشه؟", "25*4"),
])
def test_router_preserves_complete_expression(text, expression):
    assert ToolRouter().choose(text) == ("calculate", {"expression": expression})


def test_router_does_not_select_one_of_multiple_expressions():
    assert ToolRouter().choose("۲+۳ و ۴+۵") == (None, {})


@pytest.mark.parametrize("text,expected", [
    ("(۲ + ۳) × ۴ چند میشه؟", 20),
    ("۱۲٫۵ + ۲٫۵", 15),
    ("۲۰ // ۳", 6),
])
def test_complete_expression_reaches_bounded_calculator(tmp_path, text, expected):
    from types import SimpleNamespace
    from tools.builtin import build_registry

    registry = build_registry(tmp_path, SimpleNamespace(search=lambda *a: []))
    name, args = ToolRouter().choose(text)
    assert registry.run(name, **args) == expected
