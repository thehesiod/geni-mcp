import pytest
from mcp.server.mcpserver.exceptions import ToolError

from geni_mcp_server.api import GeniAPI, NoChanges
from geni_mcp_server.parsers import grave_location, parse_source_assistant_list, parse_source_assistant_review
from tests.conftest import FakeHTTP, FakeResponse
from tests.fixtures import _LOC, EDIT_BASICS_PAGE

_CARD = """<div class="source-assistant-review-grid review-item">
<div class="profile-details-grid node-0"><div class="profile-details flt_l">
<div class="profile-name"><a href="/people/Otto-Schmidt/{pid}">Otto Schmidt</a></div>
<div class="flt_l">Born: 3/4/1890</div><div class="flt_l">Death: 5/6/1950</div></div>
<div class="source-assistant-profile-grid"><div class="source-assistant-profile-label">Parents:</div>
<div class="source-assistant-profile-value">Karl Schmidt &amp; Anna Weber</div></div></div>
<div class="source-assistant-source-card"><div class="source-assistant-delete-card" data-delete-id="{qid}">X</div>
<div class="source-details-title"><strong>Otto Schmidt</strong> in {src}</div>
<div class="source-thumbnail"><img src="//images.example/headstone/{qid}.jpg"></div>
<div class="source-match-detail-grid"><div class="source-match-detail-matched-on">Cited on 11/30/2026 by you</div>
<div class='source-match-label'>Birth: </div><div class='source-match-value'>Mar 4 1890</div>
<div class='source-match-label'>Burial: </div><div class='source-match-value'><div class="event_place">Old Cemetery - Brusque</div></div></div>
<div class="source-adds-details flt_l">date of burial</div>
<form action="/source-assistant/review/{qid}?redirect=false&sort_by=recent&node_index=0" method="post"><button>Review</button></form>
</div></div>"""

SA_LIST = ("<html><body><div class='source-assistant-review template-container'>"
           + _CARD.format(pid=100, qid=11, src="BillionGraves") + _CARD.format(pid=200, qid=12, src="FamilySearch")
           + "<div class='template-node template-node-replace' data-template-params='{\"page\":1 }'></div>"
           "<div class='pagination-sa-items'>Showing 2 of 3</div></div></body></html>")
SA_MORE = _CARD.format(pid=100, qid=13, src="BillionGraves")

_ROW = """<tr data-citation-id="{cid}" class="source-assistant-table-row-compare">
<td class="source-assistant-table-profile-side profile-grid values {cls}"><div class="profile-field flt_r">{field}:</div>
<div class="profile-value">{pv}</div></td>
<td class="source-assistant-table-middle-controls">{button}</td>
<td class="source-assistant-table-source-side source-grid values {cls}"><div class="citation-field flt_r">{field}:</div>
<div class="citation-value">{sv}</div></td></tr>"""


def _row(cid: str, field: str, pv: str, sv: str, *, copy: bool = False, extra: str = "") -> str:
    button = (f'<button id="single-copy-over-{cid}" data-id="{cid}" data-poruid="100" data-src="900" '
              f'class="single-copy-over"></button>') if copy else ""
    return _ROW.format(cid=cid, field=field, pv=pv, sv=sv, button=button + extra,
                       cls="" if copy else "no-conflict-table-row")


SA_REVIEW = f"""<html><body><div id="source-assistant-form">
<table id='source-assistant-11' data-assistant-id="11" class="source-assistant-table">
<tr class="source-assistant-table-row-header"><th>Geni World Family Tree</th><th></th><th>BillionGraves</th></tr>
<tr class="source-assistant-table-row-header"><td class="source-assistant-table-profile-side">
<div class="source-assistant-profile-name"><a href="/people/Otto-Schmidt/100" data-profile-id="100">Otto Schmidt</a></div>
<div class="source-assistant-profile-details">March 4, 1890<br />Brusque</div></td><td></td>
<td class="source-assistant-table-source-side"><div class="source-assistant-thumbnail"><img src="https://images.example/11.jpg"></div>
<div class="source-assistant-record-name"><a href="/fwd/myheritage?profile_id=100&mh_match_id=x">Otto Schmidt</a></div>
<div class="source-assistant-adds-or-changes">New information for date of burial.</div>
<div class="source-assistant-source-desc">Cited on 11/30/2026 by you</div></td></tr>
<tr class="source-assistant-table-row-compare"><td class="source-assistant-table-profile-side">
<div class="category basic-information"><div class="flt_l">Basic Information</div><div class="flt_l"></div></div></td></tr>
{_row("501", "Date of Birth", "3/4/1890", "3/4/1890 (Mar 4 1890)")}
{_row("502", "Date of Burial", "", "(Old Cemetery)", copy=True)}
{_row("503", "Place of Burial", "", "Brusque, Santa Catarina, Brazil", copy=True)}
<tr class="source-assistant-table-row-compare"><td class="source-assistant-table-profile-side">
<div class="category relationships"><div class="flt_l">Relationships</div>
<div class="flt_l"><span class='relationship-names'>(Otto Schmidt &amp; Maria Kunz)</span></div></div></td></tr>
{_row("504", "Name", "", "Maria Schmidt", copy=True, extra='<div class="manual-edit-container"></div>')}
<tr class="source-assistant-table-row-footer"><td><input class="checkbox-skip" id="skip-this_900" name="skip-this[900]" type="checkbox" value="true" /></td></tr>
</table>
<form action="/source_assistant_queues/update_profile_data?user_id=555001" id="source-assistant-data" method="post">
<input name="authenticity_token" type="hidden" value="tok" />
<input id="source-assistant-redirect" name="source-assistant-redirect" type="hidden" value="false" />
<input id="source-assistant-ignore-ids" name="source-assistant-ignore-ids" type="hidden" value="" />
<input id="source-assistant-skipped-ids" name="source-assistant-skipped-ids" type="hidden" value="" />
<input id="source-assistant-citation-ids" name="source-assistant-citation-ids" type="hidden" value="" />
<input id="source-assistant-extract-all-ids" name="source-assistant-extract-all-ids" type="hidden" value="" />
<input id="source-assistant-queue-ids" name="source-assistant-queue-ids" type="hidden" value="11" />
</form></div></body></html>"""

LIVING_BASICS = EDIT_BASICS_PAGE.replace(
    'value="true"><input type="radio" name="page_profile[is_alive]" value="false" checked>',
    'value="true" checked><input type="radio" name="page_profile[is_alive]" value="false">')


def _post_body(http: FakeHTTP) -> dict[str, str]:
    [post] = [c for c in http.calls if c["method"] == "POST"]
    return dict(post["data"]) | {"__url__": post["url"]}


def test_parse_source_assistant_list() -> None:
    page = parse_source_assistant_list(SA_LIST)
    assert (page["shown"], page["total"], page["next_page"]) == (2, 3, 1)
    first = page["items"][0]
    assert first | {"profile_summary": None} == first | {
        "queue_id": "11", "profile_id": "100", "profile_name": "Otto Schmidt", "source_type": "BillionGraves",
        "record_name": "Otto Schmidt", "matched_on": "Cited on 11/30/2026 by you",
        "record_fields": {"Birth": "Mar 4 1890", "Burial": "Old Cemetery - Brusque"},
        "new_information": "date of burial", "image_url": "https://images.example/headstone/11.jpg",
        "profile_family": {"Parents": "Karl Schmidt & Anna Weber"}, "profile_summary": None}
    assert first["profile_summary"] == ["Born: 3/4/1890", "Death: 5/6/1950"]


def test_parse_source_assistant_review() -> None:
    review = parse_source_assistant_review(SA_REVIEW)
    assert (review["queue_id"], review["source_type"], review["source_id"], review["profile_id"]) == (
        "11", "BillionGraves", "900", "100")
    assert review["record_link"] == "https://www.geni.com/fwd/myheritage?profile_id=100&mh_match_id=x"
    by_id = {r["citation_id"]: r for r in review["rows"]}
    assert by_id["501"] | {} == {"citation_id": "501", "category": "Basic Information", "field": "Date of Birth",
                                 "profile_value": "3/4/1890", "source_value": "3/4/1890 (Mar 4 1890)",
                                 "differs": False, "copyable": False, "needs_ui": False, "target_id": None}
    assert (by_id["502"]["copyable"], by_id["502"]["profile_value"], by_id["502"]["differs"]) == (True, None, True)
    assert by_id["504"]["category"] == "Relationships (Otto Schmidt & Maria Kunz)"
    assert (by_id["504"]["copyable"], by_id["504"]["needs_ui"]) == (False, True)


async def test_source_suggestions_paginates_and_filters(api: GeniAPI, http: FakeHTTP) -> None:
    http.responses = [FakeResponse(200, SA_LIST), FakeResponse(200, SA_MORE)]
    result = await api.source_suggestions(profile_id="100", source_type="billiongraves")
    assert (result["total_pending"], result["listed"]) == (3, 3)
    assert [i["queue_id"] for i in result["items"]] == ["11", "13"]
    assert http.calls[1]["url"].startswith("https://www.geni.com/source_assistant_queues/get_more_items")


async def test_review_accept_all_then_save(api: GeniAPI, http: FakeHTTP) -> None:
    http.responses = [FakeResponse(200, SA_REVIEW), FakeResponse(200, EDIT_BASICS_PAGE)]
    plan = await api.review_source_suggestion("11", "accept", citation_ids=None, allow_living=False, dry_run=True)
    assert [(c["citation_id"], c["before"], c["after"]) for c in plan["changes"]] == [
        ("502", None, "(Old Cemetery)"), ("503", None, "Brusque, Santa Catarina, Brazil")]
    assert plan["warnings"] == ["Date of Burial: source value '(Old Cemetery)' contains no digits — "
                                "probably not a usable date"]
    assert plan["not_included_needs_ui"] == ["Name"]
    assert not [c for c in http.calls if c["method"] == "POST"]

    http.responses = [FakeResponse(302, "", headers={"location": "https://www.geni.com/"})]  # both forms cached
    saved = await api.review_source_suggestion("11", "accept", citation_ids=None, allow_living=False, dry_run=False)
    assert saved["saved"] is True
    body = _post_body(http)
    assert body["__url__"] == "https://www.geni.com/source_assistant_queues/update_profile_data?user_id=555001"
    assert (body["source-assistant-citation-ids"], body["source-assistant-extract-all-ids"],
            body["source-assistant-ignore-ids"], body["source-assistant-queue-ids"]) == ("502,503", "11", "", "11")


async def test_review_partial_and_reject(api: GeniAPI, http: FakeHTTP) -> None:
    http.responses = [FakeResponse(200, SA_REVIEW), FakeResponse(200, EDIT_BASICS_PAGE), FakeResponse(200, "")]
    await api.review_source_suggestion("11", "accept", citation_ids=["503"], allow_living=False, dry_run=False)
    body = _post_body(http)
    assert (body["source-assistant-citation-ids"], body["source-assistant-extract-all-ids"]) == ("503", "")

    http.calls.clear()
    http.responses = [FakeResponse(200, SA_REVIEW), FakeResponse(302, "")]
    plan = await api.review_source_suggestion("11", "reject", citation_ids=None, allow_living=False, dry_run=False)
    assert "changes" not in plan
    body = _post_body(http)
    assert (body["source-assistant-ignore-ids"], body["source-assistant-citation-ids"]) == ("11", "")


async def test_review_guards(api: GeniAPI, http: FakeHTTP) -> None:
    http.responses = [FakeResponse(200, SA_REVIEW)]
    with pytest.raises(ToolError, match="needs a profile/union/address choice"):
        await api.review_source_suggestion("11", "accept", citation_ids=["504"], allow_living=False, dry_run=True)
    with pytest.raises(ToolError, match="nothing to copy"):
        await api.review_source_suggestion("11", "accept", citation_ids=["501"], allow_living=False, dry_run=True)
    with pytest.raises(ToolError, match="not on this item"):
        await api.review_source_suggestion("11", "accept", citation_ids=["999"], allow_living=False, dry_run=True)
    with pytest.raises(ToolError, match="only apply to action='accept'"):
        await api.review_source_suggestion("11", "reject", citation_ids=["502"], allow_living=False, dry_run=True)

    http.responses = [FakeResponse(200, LIVING_BASICS)]
    with pytest.raises(ToolError, match="is living"):
        await api.review_source_suggestion("11", "accept", citation_ids=None, allow_living=False, dry_run=True)
    api.client.invalidate_form("/profile/edit_basics/100")
    http.responses = [FakeResponse(200, LIVING_BASICS)]
    plan = await api.review_source_suggestion("11", "accept", citation_ids=None, allow_living=True, dry_run=True)
    assert plan["profile_is_alive"] == "true"


BASICS_WITH_BURIAL = EDIT_BASICS_PAGE.replace(
    '<input type="submit" name="commit"',
    _LOC.format(p="burial_location", place="", city="", country="", lat="") + '<input type="submit" name="commit"')


def test_review_grave_details() -> None:
    grave = parse_source_assistant_review(SA_REVIEW)["grave"]
    assert grave | {"note": None} == {
        "cemetery": "Old Cemetery", "place": "Brusque, Santa Catarina, Brazil", "plot": None, "gps": None,
        "memorial_url": None, "note": None,
        "suggested_burial_location": {"place_name": "Old Cemetery", "city": "Brusque", "state": "Santa Catarina",
                                      "country": "Brazil"}}
    assert "not on Geni" in grave["note"]
    assert grave_location(None, "Brusque, Brusque, Santa Catarina, Brazil") == {
        "city": "Brusque", "county": "Brusque", "state": "Santa Catarina", "country": "Brazil"}
    assert grave_location("X", "Brazil") is None
    card = parse_source_assistant_list(SA_LIST)["items"][0]["grave"]
    assert (card["cemetery"], card["place"]) == ("Old Cemetery", "Brusque")


async def test_review_warns_repeated_place_part(api: GeniAPI, http: FakeHTTP) -> None:
    page = SA_REVIEW.replace(">Brusque, Santa Catarina, Brazil<", ">Brusque, Brusque, Santa Catarina, Brazil<")
    http.responses = [FakeResponse(200, page), FakeResponse(200, EDIT_BASICS_PAGE)]
    plan = await api.review_source_suggestion("11", "accept", citation_ids=["503"], allow_living=False, dry_run=True)
    assert plan["warnings"] == ["Place of Burial: source value 'Brusque, Brusque, Santa Catarina, Brazil' repeats "
                                "'Brusque' (city + county pattern) — check before copying"]


async def test_review_burial_location_only(api: GeniAPI, http: FakeHTTP) -> None:
    spec = {"place_name": "Old Cemetery", "city": "Brusque", "state": "Santa Catarina", "country": "Brazil"}
    http.responses = [FakeResponse(200, SA_REVIEW), FakeResponse(200, BASICS_WITH_BURIAL)]
    plan = await api.review_source_suggestion("11", "accept", citation_ids=[], allow_living=False, dry_run=True,
                                              burial_location=spec)
    assert plan["changes"] == []
    assert {c["field"]: c["after"] for c in plan["burial_place"]["changes"]}.items() >= {
        "burial_location[place_name]": "Old Cemetery", "burial_location[city]": "Brusque"}.items()

    http.responses = [FakeResponse(302, "")]  # both forms cached → only the edit_basics POST
    saved = await api.review_source_suggestion("11", "accept", citation_ids=[], allow_living=False, dry_run=False,
                                               burial_location=spec)
    assert saved["burial_place"]["saved"] is True
    assert [c["url"] for c in http.calls if c["method"] == "POST"] == ["https://www.geni.com/profile/edit_basics/100"]

    with pytest.raises(ToolError, match="copies nothing"):
        await api.review_source_suggestion("11", "accept", citation_ids=[], allow_living=False, dry_run=True)
    with pytest.raises(ToolError, match="only apply to action='accept'"):
        await api.review_source_suggestion("11", "reject", citation_ids=None, allow_living=False, dry_run=True,
                                           burial_location=spec)


async def test_review_refuses_rows_targeting_other_profiles(api: GeniAPI, http: FakeHTTP) -> None:
    page = SA_REVIEW.replace('data-id="503" data-poruid="100"', 'data-id="503" data-poruid="777"')
    http.responses = [FakeResponse(200, page)]
    with pytest.raises(ToolError, match="target a union or another profile"):
        await api.review_source_suggestion("11", "accept", citation_ids=None, allow_living=False, dry_run=True)


async def test_review_burial_location_already_set(api: GeniAPI, http: FakeHTTP) -> None:
    spec = {"place_name": "Old Cemetery", "city": "Brusque", "state": "Santa Catarina", "country": "Brazil"}
    stored = BASICS_WITH_BURIAL.replace('name="burial_location[place_name]" value=""',
                                        'name="burial_location[place_name]" value="Old Cemetery"').replace(
        'name="burial_location[city]" value=""', 'name="burial_location[city]" value="Brusque"').replace(
        'name="burial_location[state]" value=""', 'name="burial_location[state]" value="Santa Catarina"').replace(
        'name="burial_location[country]" value=""', 'name="burial_location[country]" value="Brazil"')
    http.responses = [FakeResponse(200, SA_REVIEW), FakeResponse(200, stored), FakeResponse(302, "")]
    saved = await api.review_source_suggestion("11", "accept", citation_ids=["503"], allow_living=False,
                                               dry_run=False, burial_location=spec)
    assert saved["burial_place"]["unchanged"] is True
    assert [c["url"] for c in http.calls if c["method"] == "POST"] == [
        "https://www.geni.com/source_assistant_queues/update_profile_data?user_id=555001"]
    # The save invalidates both the review page and the profile's Edit Basics form (its values just changed).
    http.responses = [FakeResponse(200, SA_REVIEW), FakeResponse(200, stored)]
    with pytest.raises(NoChanges):
        await api.review_source_suggestion("11", "accept", citation_ids=[], allow_living=False, dry_run=True,
                                           burial_location=spec)


async def test_source_suggestions_continues_without_next_marker(api: GeniAPI, http: FakeHTTP) -> None:
    # A continuation fragment carries no next-page marker; while the total says more remain, the next page is read.
    first = SA_LIST.replace("Showing 2 of 3", "Showing 2 of 4")
    http.responses = [FakeResponse(200, first), FakeResponse(200, SA_MORE),
                      FakeResponse(200, _CARD.format(pid=300, qid=14, src="BillionGraves"))]
    result = await api.source_suggestions()
    assert (result["listed"], result["complete"]) == (4, True)
    assert [c["params"]["page"] for c in http.calls[1:]] == ["1", "2"]


async def test_review_rereads_basics_before_burial_edit(api: GeniAPI, http: FakeHTTP) -> None:
    # The Source Assistant save changes the profile, so the burial edit must re-read Edit Basics instead of posting
    # the stale cached copy back (which would undo the accepted values).
    spec = {"place_name": "New Cemetery", "city": "Brusque", "state": "Santa Catarina", "country": "Brazil"}
    http.responses = [FakeResponse(200, SA_REVIEW), FakeResponse(200, BASICS_WITH_BURIAL), FakeResponse(302, ""),
                      FakeResponse(200, BASICS_WITH_BURIAL), FakeResponse(302, "", {"location": "/people/x/100"})]
    await api.review_source_suggestion("11", "accept", citation_ids=["503"], allow_living=False, dry_run=False,
                                       burial_location=spec)
    urls = [(c["method"], c["url"].split("?")[0]) for c in http.calls]
    sa_post = urls.index(("POST", "https://www.geni.com/source_assistant_queues/update_profile_data"))
    assert ("GET", "https://www.geni.com/profile/edit_basics/100") in urls[sa_post:]
