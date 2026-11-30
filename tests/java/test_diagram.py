import pytest

from tests.java.test_exceptions import run_jvm


@pytest.mark.parametrize("scenario", ["editing_workflow", "geometry_contract", "viewport_contract", "layout_contract"])
def test_diagram_jvm_contract(tmp_path, scenario):
    result = run_jvm(f'''
from tests.diagram_cases import {scenario}
def main() -> str:
    {scenario}()
    return "verified"
''', tmp_path)
    assert result.returncode == 0, result.stderr
    assert result.stdout == "verified"
