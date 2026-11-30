from tests.java.test_context_managers import assert_text_matches_python
from tests.java.test_exceptions import assert_compiles_to_android_dex
from tests.model_patterns_contract import matcher_source

SOURCE = '''from tests.model_patterns_contract import check_patterns
def main() -> str:
    return check_patterns()
'''


def test_model_patterns_match_python(tmp_path):
    assert_text_matches_python(SOURCE, tmp_path)


def test_schema_patterns_are_shared_but_decoded_lists_remain_independent(tmp_path):
    assert_text_matches_python('''from pydantic import BaseModel, Field
from pyjs.lib.pydantic.patterns import decode_pattern

class Mark(BaseModel):
    value: str = Field(pattern="^x$")

class Pair(BaseModel):
    left: str = Field(pattern="^x$")
    right: str = Field(pattern="^y$")

def main() -> str:
    table = decode_pattern("1,1,1;0,0,0;0,120,120")
    table[0][0] = 0
    assert decode_pattern("1,1,1;0,0,0;0,120,120")[0][0] == 1
    for index in range(3):
        assert Mark.model_validate_json('{"value":"x"}').value == "x"
        assert Pair.model_validate_json('{"left":"x","right":"y"}').right == "y"
        try:
            Pair.model_validate_json('{"left":"y","right":"x"}')
        except ValueError:
            continue
        raise AssertionError("applied the wrong schema pattern")
    return "ok"
''', tmp_path)
    assert len(list(tmp_path.glob("*$SchemaPattern$*.class"))) == 2


def test_model_patterns_compile_to_android(tmp_path):
    assert_compiles_to_android_dex('''from tests.model_patterns_contract import check_patterns, check_large_and_grouped_patterns
def main() -> str:
    return check_patterns() + check_large_and_grouped_patterns()
''', tmp_path)


def test_portable_matcher_cases_on_jvm(tmp_path):
    assert_text_matches_python(matcher_source(), tmp_path)


def test_large_and_grouped_patterns_on_jvm(tmp_path):
    assert_text_matches_python('''from tests.model_patterns_contract import check_large_and_grouped_patterns
def main() -> str:
    return check_large_and_grouped_patterns()
''', tmp_path)
