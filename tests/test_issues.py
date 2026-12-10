import pytest
from mcp.server.mcpserver.exceptions import ToolError

from geni_mcp_server.api import GeniAPI
from geni_mcp_server.parsers import parse_inconsistencies_page, parse_matches, parse_source_tab
from tests.conftest import FakeHTTP, FakeResponse
from tests.fixtures import INCONSISTENCIES_PAGE, INCONSISTENCY_MORE, MATCHES_PAGE, SOURCE_TAB


async def test_parse_inconsistencies_page() -> None:
    data = parse_inconsistencies_page(INCONSISTENCIES_PAGE)
    assert data["summary"].startswith("4 unresolved")
    assert [(t["type"], t["count"], t["loaded"], t["offset"]) for t in data["types"]] == [
        ("MissingBirthSurname", 1, 1, 1), ("ChildrenWithDifferentLastNames", 1, 0, 1), ("CitationMismatch", 3, 2, 2)]
    by_id = {i["id"]: i for i in data["inconsistencies"]}
    assert by_id["11"]["autofixes"][0]["label"] == "Use the Schmidt surname"
    assert by_id["11"]["profiles"][0]["id"] == "401"
    conflict = by_id["22"]
    assert (conflict["type"], conflict["severity"], conflict["field"]) == ("CitationMismatch", "Warning", "date of burial")
    assert (conflict["source_id"], conflict["citation_id"]) == ("6000000000000000001", "502")
    assert conflict["data_conflict_url"] == "https://www.geni.com/merge/resolve/402"


async def test_parse_source_tab() -> None:
    [src] = parse_source_tab(SOURCE_TAB)["sources"]
    assert src["doc_id"] == "6000000000000000001" and src["citation_ids"] == ["501", "502"]
    assert src["title"] == "BillionGraves"
    assert "Cited: 11/30/2026" in src["meta"]
    facts = {f["fact"]: f for f in src["facts"]}
    assert facts["Date of Death"] == {"fact": "Date of Death", "profile_value": "7/31/2007",
                                      "source_value": "Aug 1 2007", "group": None, "conflict": True,
                                      "citation_id": "501"}
    assert facts["Date of Burial"]["profile_value"] is None and facts["Date of Burial"]["conflict"]
    assert facts["Date of Birth"]["conflict"] is False
    assert facts["Wife"]["group"] == "Otto Schmidt & Erna Schmidt"
    assert facts["Himself"]["profile_value"] == "Otto Schmidt"  # duplicate class attr + HTML comment in label


async def test_parse_matches() -> None:
    data = parse_matches(MATCHES_PAGE)
    [m] = data["matches"]
    assert m["profile_id"] == "319" and m["name"] == "Ida Schmidt"
    assert m["match_counts"] == {"tree": 0, "record": 1, "smart": 2}
    assert m["relationship"] == "Your great aunt" and m["updated"] == "Today"
    assert m["adds"] == "Adds birth date and death date."
    assert data["has_next_page"] is True
    assert {t["label"] for t in data["tabs"]} == {"Matches (36)", "Requested Merges (0)"}


async def test_profile_inconsistencies_joins_source_values(api: GeniAPI, http: FakeHTTP) -> None:
    http.responses = [
        FakeResponse(200, INCONSISTENCIES_PAGE),
        FakeResponse(200, ""),  # ChildrenWithDifferentLastNames "load more" → nothing visible (hidden)
        FakeResponse(200, INCONSISTENCY_MORE),  # CitationMismatch page 2
        FakeResponse(200, SOURCE_TAB),
    ]
    data = await api.profile_inconsistencies("402", include_sources=True)
    assert [c["url"].split("?")[0] for c in http.calls] == [
        "https://www.geni.com/inconsistencies/for_profile/402",
        "https://www.geni.com/inconsistencies/for_types",
        "https://www.geni.com/inconsistencies/for_types",
        "https://www.geni.com/sources/source_tab",
    ]
    assert http.calls[2]["params"]["offset"] == "2" and http.calls[2]["params"]["id"] == "402"
    by_id = {i["id"]: i for i in data["inconsistencies"]}
    assert set(by_id) == {"11", "21", "22", "23"}
    assert by_id["21"]["source_conflict"] == {"fact": "Date of Death", "profile_value": "7/31/2007",
                                             "source_value": "Aug 1 2007", "source_title": "BillionGraves",
                                             "doc_id": "6000000000000000001"}
    assert "source_conflict" not in by_id["23"]  # citation 503 not on the tab


async def test_list_inconsistencies_first_page_only(api: GeniAPI, http: FakeHTTP) -> None:
    http.responses = [FakeResponse(200, INCONSISTENCIES_PAGE)]
    data = await api.inconsistencies("managed", ["CitationMismatch"], load_all=False)
    assert http.calls[0]["params"] == {"group": "managed"}
    assert [t["type"] for t in data["types"]] == ["CitationMismatch"]
    assert data["complete"] is False


async def test_merge_issues_params(api: GeniAPI, http: FakeHTTP) -> None:
    http.responses = [FakeResponse(200, MATCHES_PAGE)]
    await api.merge_issues("tree_matches", "402", 2)
    assert http.calls[0]["params"] == {"page": "2", "filter": "tree_matches", "focus_id": "402"}


@pytest.mark.parametrize("bad", ["1/../../account", "abc", "", "12 34"])
async def test_ids_are_validated_before_building_urls(api: GeniAPI, http: FakeHTTP, bad: str) -> None:
    with pytest.raises(ToolError, match="numeric"):
        await api.profile_page(bad)
    with pytest.raises(ToolError, match="numeric"):
        await api.update_basics(bad, {"first_name": "x"}, "en-US", dry_run=True)
    assert http.calls == []


HIDDEN_ONLY = ("<div class='template-node-replace inconsistency-row unhideable hide-from-view' data-hidden-count='2'>"
               "<div class='txt_c template-node' data-template-params='{\"inc_ids\":\"98,99\"}'></div></div>")


async def test_load_more_offsets_count_hidden_rows(api: GeniAPI, http: FakeHTTP) -> None:
    # A "load more" page holding only hidden placeholders still advances the offset (by data-hidden-count) and the
    # walk goes on to the visible rows after it.
    http.responses = [FakeResponse(200, INCONSISTENCIES_PAGE), FakeResponse(200, ""), FakeResponse(200, HIDDEN_ONLY),
                      FakeResponse(200, INCONSISTENCY_MORE)]
    data = await api.profile_inconsistencies("402", include_sources=False)
    assert [c["params"]["offset"] for c in http.calls[1:]] == ["1", "2", "4"]
    assert "23" in {i["id"] for i in data["inconsistencies"]}
