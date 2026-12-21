import ast
from pathlib import Path

from ypso_keys import api, capture, messages


def _tool_error_codes() -> set[str]:
    codes: set[str] = set()
    source_root = Path(messages.__file__).resolve().parent
    for path in source_root.rglob("*.py"):
        tree = ast.parse(path.read_text(), filename=str(path))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "ToolError"
                and node.args
                and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[0].value, str)
            ):
                codes.add(node.args[0].value)
    return codes


def test_every_tool_error_code_has_text() -> None:
    codes = _tool_error_codes()
    assert codes, "expected to find ToolError codes in the source tree"
    missing = sorted(code for code in codes if code not in messages.ERRORS)
    assert not missing, f"missing user-facing text for error codes: {missing}"


def test_every_stage_has_text() -> None:
    stages = set(capture.STAGES) | set(api.STAGES)
    missing = sorted(stage for stage in stages if stage not in messages.STAGES)
    assert not missing, f"missing user-facing text for stages: {missing}"


def test_unknown_error_code_falls_back() -> None:
    assert messages.error_text("no_such_error") == messages.ERRORS["unknown"]


def test_unknown_stage_falls_back() -> None:
    assert messages.stage_text("some_new_stage") == "Some new stage"


def test_no_messages_contain_please_or_bang() -> None:
    for code, text in messages.ERRORS.items():
        assert "please" not in text.lower(), f"error message {code} contains 'please'"
        assert "!" not in text, f"error message {code} contains '!'"
    for stage, text in messages.STAGES.items():
        assert "please" not in text.lower(), f"stage message {stage} contains 'please'"
        assert "!" not in text, f"stage message {stage} contains '!'"


def test_cancelled_message() -> None:
    assert messages.error_text("cancelled") == "Stopped. The phone was put back the way it was."
