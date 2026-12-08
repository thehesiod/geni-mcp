import pytest

from geni_mcp_server.forms import FormNotFound, diff_forms, parse_form
from tests.fixtures import EDIT_BASICS_PAGE


def _form():
    return parse_form(EDIT_BASICS_PAGE, action_contains="edit_basics")


async def test_parse_picks_form_and_serializes_like_a_browser() -> None:
    form = _form()
    assert form.action == "/profile/edit_basics/100"
    assert form.method == "post"
    assert form.get("authenticity_token") == "tok123"
    assert form.get("page_profile[gender]") == "f"  # only the checked radio
    assert form.get("page_profile[birth_date][range]") == "between"  # selected option
    assert form.get("page_profile[death_date][range]") == "exact"  # first option when none selected
    assert form.get("commit") is None  # submit buttons aren't serialized
    assert form.get("disabled_thing") is None
    assert form.has("page_profile[gender]")


async def test_unchecked_controls_are_declared_but_not_submitted() -> None:
    form = _form()
    # hidden "false" is submitted, the unchecked checkbox twin is not
    assert [v for n, v in form.pairs if n == "page_profile[birth_date][circa]"] == ["false"]
    assert form.has("page_profile[birth_date][circa]")


async def test_set_replaces_duplicates_in_place() -> None:
    form = parse_form('<form action="/x" method="post"><input type="hidden" name="a" value="1">'
                      '<input type="hidden" name="b" value="2"><input type="checkbox" name="a" value="t" checked>'
                      '</form>')
    assert form.get("a") == "t"  # Rails keeps the last value
    form.set("a", "false")
    assert form.pairs == [("a", "false"), ("b", "2")]
    form.set("c", "3")
    assert form.pairs[-1] == ("c", "3")


async def test_diff_skips_csrf_and_old_twins() -> None:
    before = _form()
    after = before.clone()
    after.set("page_profile[names][en-US][last_name]", "Schmitt")
    after.set("page_profile[names][en-US][old_last_name]", "tampered")
    after.set("old_birth_location[city]", "tampered")
    after.set("authenticity_token", "other")
    assert diff_forms(before, after) == [
        {"field": "page_profile[names][en-US][last_name]", "before": "Schmidt", "after": "Schmitt"}]
    assert before.get("page_profile[names][en-US][last_name]") == "Schmidt"  # clone is deep


async def test_missing_form_raises() -> None:
    with pytest.raises(FormNotFound):
        parse_form(EDIT_BASICS_PAGE, form_id="nope")
