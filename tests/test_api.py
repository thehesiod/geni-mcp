import json

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from geni_mcp_server.api import GeniAPI
from tests.conftest import FakeHTTP, FakeResponse
from tests.fixtures import EDIT_BASICS_PAGE, EDIT_RELATIONSHIPS_PAGE, IFS_LIGHTBOX, PROFILE_PAGE


def _posted(http: FakeHTTP) -> dict[str, list[str]]:
    [post] = [c for c in http.calls if c["method"] == "POST"]
    out: dict[str, list[str]] = {}
    for name, value in post["data"]:
        out.setdefault(name, []).append(value)
    return out


async def test_update_basics_dry_run_then_commit_uses_one_read(api: GeniAPI, http: FakeHTTP) -> None:
    http.responses = [FakeResponse(200, EDIT_BASICS_PAGE)]
    fields = {"last_name": "Schmitt", "nicknames": ["Anna Weber"],
              "birth_date": {"range": "between", "year": 1893, "end_year": 1895}}
    preview = await api.update_basics("100", fields, "en-US", dry_run=True)
    assert preview["dry_run"] is True
    assert {c["field"]: (c["before"], c["after"]) for c in preview["changes"]} == {
        "page_profile[names][en-US][last_name]": ("Schmidt", "Schmitt"),
        "page_profile[names][en-US][nicknames]": ("Anna Weber, Ana Weber", "Anna Weber"),
        "page_profile[birth_date][end_year]": ("1894", "1895"),
    }
    assert not [c for c in http.calls if c["method"] == "POST"]

    http.responses = [FakeResponse(302, "", {"location": "/people/Anna-Schmitt/100"})]
    saved = await api.update_basics("100", fields, "en-US", dry_run=False)
    assert saved["saved"] is True and saved["changes"] == preview["changes"]
    assert [c["method"] for c in http.calls] == ["GET", "POST"]  # approval re-used the cached form

    body = _posted(http)
    assert body["page_profile[names][en-US][last_name]"] == ["Schmitt"]
    assert body["page_profile[names][en-US][old_last_name]"] == ["Schmidt"]  # twin untouched
    assert body["page_profile[birth_date][circa]"] == ["false"]
    assert body["authenticity_token"] == ["tok123"]
    assert body["page_profile[gender]"] == ["f"]  # unrelated fields round-tripped


async def test_location_replacement_clears_coordinates(api: GeniAPI, http: FakeHTTP) -> None:
    http.responses = [FakeResponse(200, EDIT_BASICS_PAGE)]
    preview = await api.update_basics(
        "100", {"birth_location": {"city": "Volhynia", "country": "Ukraine"}}, "en-US", dry_run=True)
    changed = {c["field"]: c["after"] for c in preview["changes"]}
    assert changed["birth_location[latitude]"] == "" and changed["birth_location[place_name]"] == ""
    assert changed["birth_location[country]"] == "Ukraine"


async def test_update_basics_without_changes_errors(api: GeniAPI, http: FakeHTTP) -> None:
    http.responses = [FakeResponse(200, EDIT_BASICS_PAGE)]
    with pytest.raises(ToolError, match="No changes"):
        await api.update_basics("100", {"last_name": "Schmidt"}, "en-US", dry_run=True)


async def test_rejected_edit_raises(api: GeniAPI, http: FakeHTTP) -> None:
    http.responses = [FakeResponse(200, EDIT_BASICS_PAGE), FakeResponse(200, EDIT_BASICS_PAGE),
                      FakeResponse(200, '<div class="errorExplanation">Year is invalid</div>')]
    await api.update_basics("100", {"occupation": "Farmer"}, "en-US", dry_run=True)
    api.client.invalidate_form("/profile/edit_basics/100")
    with pytest.raises(ToolError, match="Year is invalid"):
        await api.update_basics("100", {"occupation": "Farmer"}, "en-US", dry_run=False)


async def test_update_union(api: GeniAPI, http: FakeHTTP) -> None:
    http.responses = [FakeResponse(200, EDIT_BASICS_PAGE), FakeResponse(200, EDIT_RELATIONSHIPS_PAGE)]  # permission gate, form
    preview = await api.update_union(
        "100", "900", union_type=None, marriage_date={"year": 1916, "month": 9, "day": 9},
        marriage_location=None, divorce_date=None, divorce_location=None, parent_modifier=None, dry_run=True)
    assert {c["field"]: c["after"] for c in preview["changes"]} == {"marriage[900][marriage_date][day]": "9"}

    with pytest.raises(ToolError, match="not one of"):
        await api.update_union("100", "999", union_type="partner", marriage_date=None, marriage_location=None,
                               divorce_date=None, divorce_location=None, parent_modifier=None, dry_run=True)


async def test_get_unions(api: GeniAPI, http: FakeHTTP) -> None:
    http.responses = [FakeResponse(200, EDIT_RELATIONSHIPS_PAGE)]
    u = await api.unions("100")
    assert u["partner_unions"][0]["union_id"] == "900"


async def test_add_child_dry_run_and_commit(api: GeniAPI, http: FakeHTTP) -> None:
    http.responses = [FakeResponse(200, IFS_LIGHTBOX)]
    fields = {"first_name": "Otto", "last_name": "Schmidt", "gender": "male", "is_alive": False,
              "birth_date": {"year": 1920}}
    preview = await api.add_relative("100", "child", fields, union_id=None, relationship_modifier="bio",
                                     locale="en-US", dry_run=True)
    assert preview["union_id"] == "900"  # the only partner union
    new = {c["field"]: c["after"] for c in preview["new_profile"]}
    assert new["gender"] == "m" and new["page_profile_is_alive"] == "false"
    assert new["primary_email"] == "" and new["add_more"] is None

    http.responses = [FakeResponse(200, json.dumps({"status": "OK", "profile_id": 7777, "union_id": 900}))]
    saved = await api.add_relative("100", "child", fields, union_id=None, relationship_modifier="bio",
                                   locale="en-US", dry_run=False)
    assert saved["profile_id"] == "7777"
    [post] = [c for c in http.calls if c["method"] == "POST"]
    assert post["url"] == "https://www.geni.com/profile/process_ifs/100?from=ifs_lb"
    body = _posted(http)
    assert body["relationship"] == ["child"] and body["union_id"] == ["900"]
    assert body["birth_date[year]"] == ["1920"]
    assert "add_more" not in body


async def test_add_parent_requires_union_choice_when_one_parent_exists(api: GeniAPI, http: FakeHTTP) -> None:
    http.responses = [FakeResponse(200, IFS_LIGHTBOX)]
    with pytest.raises(ToolError, match="Pass union_id"):
        await api.add_relative("100", "parent", {"first_name": "X", "gender": "male", "is_alive": False},
                               union_id=None, relationship_modifier="bio", locale="en-US", dry_run=True)


async def test_add_refused_by_geni(api: GeniAPI, http: FakeHTTP) -> None:
    http.responses = [FakeResponse(200, IFS_LIGHTBOX),
                      FakeResponse(200, json.dumps({"status": "ALERT", "text": "Nope"}))]
    with pytest.raises(ToolError, match="refused"):
        await api.add_relative("100", "spouse", {"first_name": "Y", "gender": "male", "is_alive": False},
                               union_id=None, relationship_modifier="bio", locale="en-US", dry_run=False)


async def test_ancestors_bfs(api: GeniAPI, http: FakeHTTP) -> None:
    parent = PROFILE_PAGE.replace("Daughter of", "Son of")
    no_parents = "<html><h1 itemprop='name'>Old</h1><table class='data_table'></table></html>"
    http.responses = [
        FakeResponse(302, "", {"location": "/people/Anna-Schmidt/100"}), FakeResponse(200, PROFILE_PAGE),
        FakeResponse(200, parent), FakeResponse(200, no_parents),
    ]
    # 201's page reuses the fixture (lists 201/202 as parents), so the walk stops at the generation limit.
    out = await api.ancestors("100", generations=1)
    assert [(p["id"], p["generation"]) for p in out["people"]] == [("100", 0), ("201", 1), ("202", 1)]
    assert http.calls[2]["url"] == "https://www.geni.com/people/Hans-Weber/201"  # slug learned, no redirect
