import pytest

from pyjs import js
from pyjs.ui.selection import Selection


@js
def test_selection_preserves_keys_and_only_drops_removed_values():
    original = ["a,b", "", "a,b", "c"]
    selection = Selection(original, multiple=True)
    assert selection.values == ["a,b", "", "c"]
    selection.choose("a,b")
    assert selection.values == ["", "c"]
    assert original == ["a,b", "", "a,b", "c"]
    selection.choose("a,b")
    selection.retain(["a,b", ""])
    assert selection.values == ["", "a,b"]

    single = Selection()
    assert single.value is None
    single.choose("")
    assert single.value == ""
    single.choose("a,b")
    assert single.value == "a,b"
    single.retain([])
    assert single.value is None


def test_selection_rejects_ambiguous_single_values_without_changing_state():
    single = Selection(["one"])
    with pytest.raises(ValueError, match="at most one"):
        single.set(["two", "three"])
    assert single.value == "one"
    with pytest.raises(ValueError, match="Use values"):
        _ = Selection(["one", "two"], multiple=True).value
