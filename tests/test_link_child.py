import json
import pytest
from mcp.server.mcpserver.exceptions import ToolError

from geni_mcp_server.api import GeniAPI
from geni_mcp_server.parsers import parse_merge_compare
from tests.conftest import FakeHTTP, FakeResponse
from tests.fixtures import DELETABLE_RELATIONSHIPS, EDIT_BASICS_PAGE, IFS_LIGHTBOX

# The real Add Family form also has middle/maiden name boxes.
IFS = IFS_LIGHTBOX.replace(
    '<input type="text" name="page_profile[names][en-US][last_name]" value="">',
    '<input type="text" name="page_profile[names][en-US][last_name]" value="">'
    '<input type="text" name="page_profile[names][en-US][middle_name]" value="">'
    '<input type="text" name="page_profile[names][en-US][maiden_name]" value="">')
NO_PARENTS = DELETABLE_RELATIONSHIPS.replace(
    DELETABLE_RELATIONSHIPS[DELETABLE_RELATIONSHIPS.index("<li id='800_child'>"):
                            DELETABLE_RELATIONSHIPS.index("<li id='900_partner'>")], "")
LINKED = NO_PARENTS.replace("<li id='900_partner'>", "<li id='900_child'><label>Parents: Karl Schmidt &amp; Anna Schmidt"
                                                     "</label></li><li id='900_partner'>")

COMPARE_OK = """<html><body><script>Tr8n.csrfToken = "tok";</script><div id="compare_action">
<form action="/merge/compare/100" id="compare_form" method="post"><input name="authenticity_token" value="tok">
<input type="hidden" name="return" value=""><div class="side_by_side_warnings"><h3>These profiles may not be the same
person!</h3><li>Living status does not match</li></div>
<a href="#" id="yes_button" data-onclick="yesClick()"><span>Yes, merge these profiles</span></a></form>
<script> function yesClick() { if(!sent_compare_form) { sent_compare_form = true;
jQuery('#compare_form').attr('action', "/merge/merge?complete=1&ids=7777%2C100"); submitFormWithFeedback('compare_form'); } }
function noClick() { jQuery('#compare_form').attr('action', "/profile/index/100"); } </script></div></body></html>"""
COMPARE_BLOCKED = """<html><body><div id="flash_error">Cannot merge this profile with his son</div>
<form action="/merge/compare/100" id="compare_form" method="post"><a id="no_button">No, they're different</a></form>
<script> function noClick() { jQuery('#compare_form').attr('action', "/profile/index/7777"); } </script></body></html>"""


def test_parse_merge_compare() -> None:
    ok = parse_merge_compare(COMPARE_OK)
    assert ok["merge_path"] == "/merge/merge?complete=1&ids=7777%2C100" and ok["blocked"] is None
    assert ok["warnings"] == ["Living status does not match"]
    blocked = parse_merge_compare(COMPARE_BLOCKED)
    assert blocked["merge_path"] is None and blocked["blocked"] == "Cannot merge this profile with his son"


async def test_link_existing_child_dry_run(api: GeniAPI, http: FakeHTTP) -> None:
    http.responses = [FakeResponse(200, EDIT_BASICS_PAGE), FakeResponse(200, NO_PARENTS), FakeResponse(200, IFS)]
    plan = await api.link_existing_child("300", "100", union_id=None, relationship_modifier="bio", dry_run=True)
    assert all(c["method"] == "GET" for c in http.calls)
    diff = plan["relationship_diff"]
    assert diff["parents_before"] == [] and diff["parents_after"]["union_id"] == "900"
    assert diff["parents_after"]["label"] == "Karl Schmidt Anna Schmidt"
    new = {c["field"]: c["after"] for c in plan["placeholder"]}
    assert new["page_profile[names][en-US][first_name]"] == "Anna"
    assert new["page_profile[names][en-US][maiden_name]"] == "Weber"
    assert new["gender"] == "f" and new["page_profile_is_alive"] == "false"


async def test_link_existing_child_refuses_when_parents_exist(api: GeniAPI, http: FakeHTTP) -> None:
    http.responses = [FakeResponse(200, EDIT_BASICS_PAGE), FakeResponse(200, DELETABLE_RELATIONSHIPS)]
    with pytest.raises(ToolError, match="already has parents"):
        await api.link_existing_child("300", "100", union_id=None, relationship_modifier="bio", dry_run=True)


async def test_link_existing_child_creates_merges_and_verifies(api: GeniAPI, http: FakeHTTP) -> None:
    http.responses = [
        FakeResponse(200, EDIT_BASICS_PAGE), FakeResponse(200, NO_PARENTS), FakeResponse(200, IFS),
        FakeResponse(200, json.dumps({"text": "OK", "profile_id": 7777, "union_id": 900})),
        FakeResponse(200, COMPARE_OK),
        FakeResponse(302, "", {"location": "/people/Anna-Schmidt/100"}),
        FakeResponse(200, LINKED),
    ]
    result = await api.link_existing_child("300", "100", union_id=None, relationship_modifier="bio", dry_run=False)
    assert result["saved"] and result["placeholder_id"] == "7777" and result["parent_union_id"] == "900"
    assert [p["union_id"] for p in result["parents_now"]] == ["900"]
    posts = [c for c in http.calls if c["method"] == "POST"]
    assert [p["url"] for p in posts] == ["https://www.geni.com/profile/process_ifs/300?from=ifs_lb",
                                         "https://www.geni.com/merge/merge?complete=1&ids=7777,100"]  # yarl decodes %2C
    assert posts[1]["data"] == [("authenticity_token", "tok"), ("return", "")]
    compare = next(c for c in http.calls if "/merge/compare/" in c["url"])
    assert compare["params"] == {"to": "7777"}


async def test_link_existing_child_reports_placeholder_when_merge_blocked(api: GeniAPI, http: FakeHTTP) -> None:
    http.responses = [
        FakeResponse(200, EDIT_BASICS_PAGE), FakeResponse(200, NO_PARENTS), FakeResponse(200, IFS),
        FakeResponse(200, json.dumps({"text": "OK", "profile_id": 7777, "union_id": 900})),
        FakeResponse(200, COMPARE_BLOCKED),
    ]
    with pytest.raises(ToolError, match=r"placeholder 7777 .*Cannot merge this profile with his son.*compare/100\?to=7777"):
        await api.link_existing_child("300", "100", union_id=None, relationship_modifier="bio", dry_run=False)
    assert len([c for c in http.calls if c["method"] == "POST"]) == 1  # no merge POST


@pytest.mark.parametrize("last", [FakeResponse(500, "boom"), FakeResponse(200, NO_PARENTS)])
async def test_link_existing_child_final_check_names_placeholder(api: GeniAPI, http: FakeHTTP, last) -> None:
    # The placeholder already exists once the merge is POSTed: a failed or negative re-read must still say so.
    http.responses = [
        FakeResponse(200, EDIT_BASICS_PAGE), FakeResponse(200, NO_PARENTS), FakeResponse(200, IFS),
        FakeResponse(200, json.dumps({"text": "OK", "profile_id": 7777, "union_id": 900})),
        FakeResponse(200, COMPARE_OK), FakeResponse(302, "", {"location": "/people/Anna-Schmidt/100"}), last,
    ]
    with pytest.raises(ToolError, match=r"Placeholder 7777 was added .*compare/100\?to=7777"):
        await api.link_existing_child("300", "100", union_id=None, relationship_modifier="bio", dry_run=False)
