from geni_mcp_server.forms import parse_form
from geni_mcp_server.parsers import (
    own_profile_id,
    parse_basics_form,
    parse_ifs_unions,
    parse_profile_page,
    parse_search_results,
    parse_unions,
)
from tests.fixtures import (
    EDIT_BASICS_PAGE,
    EDIT_RELATIONSHIPS_PAGE,
    IFS_LIGHTBOX,
    PROFILE_PAGE,
    SEARCH_PAGE,
)


async def test_profile_page() -> None:
    p = parse_profile_page(PROFILE_PAGE, "https://www.geni.com/people/Anna-Schmidt/100")
    assert p["id"] == "100"
    assert p["name"] == "Anna Maria Schmidt"
    assert p["display_name"] == "Anna Maria Schmidt (Weber)"
    assert p["gender"] == "Female"
    assert p["privacy"] == "public"
    assert p["birth"] == {"date": "between 1893 and 1894", "date_iso": "1893-uu-uu",
                          "place": "Russia (Russian Federation)"}
    assert p["death"] == {"date": "March 2, 1950", "date_iso": "1950-03-02", "place": "Brusque, SC, Brazil",
                          "cause_of_death": "Arteriosclerosis (arterio-esclerose)"}  # real markup: no deathPlace itemprop
    assert p["added_on"] == "June 25, 2007"
    assert [m["id"] for m in p["managed_by"]] == ["300"]
    assert "Also known as Anna Weber" in p["summary"]

    fam = p["family"]
    assert [(x["id"], x["subject_is"]) for x in fam["parents"]] == [("201", "Daughter of"), ("202", "Daughter of")]
    assert [x["id"] for x in fam["partners"]] == ["300"]
    assert [x["id"] for x in fam["children"]] == ["401", "402", "403"]
    assert fam["children"][0]["name"] == "Eva Mohr (Schmidt)"
    assert fam["children"][0]["url"] == "https://www.geni.com/people/Eva-Mohr/401"
    assert [(x["id"], x["subject_is"]) for x in fam["siblings"]] == [("501", "Half sister of")]


async def test_own_profile_id() -> None:
    assert own_profile_id(PROFILE_PAGE) == "111"
    assert own_profile_id("<html></html>") is None


async def test_search_results() -> None:
    [hit] = parse_search_results(SEARCH_PAGE)
    assert hit["id"] == "100"
    assert hit["name"] == "Anna Maria Schmidt"
    assert hit["deceased"] is True
    assert hit["details"] == ['"Anna Maria Weber"', "Brazil", "(aft.1893 - d.)"]
    assert hit["family"] == ["Daughter of Hans Weber and Luise Weber", "Wife of Karl Schmidt"]
    assert hit["managed_by"][0]["id"] == "300"


async def test_basics_form() -> None:
    data = parse_basics_form(parse_form(EDIT_BASICS_PAGE, action_contains="edit_basics"))
    assert data["names"]["nicknames"] == ["Anna Weber", "Ana Weber"]
    assert data["names"]["maiden_name"] == "Weber"
    assert (data["gender"], data["is_alive"], data["private"]) == ("female", "false", "false")
    assert data["birth_date"] == {"range": "between", "year": "1893", "end_year": "1894", "circa": "false",
                                  "end_circa": "false"}
    assert data["death_date"]["month"] == "3"
    assert data["birth_location"]["country"] == "Russia"
    assert data["death_location"] is None
    assert data["baptism_date"] is None


async def test_unions() -> None:
    form = parse_form(EDIT_RELATIONSHIPS_PAGE, action_contains="edit_relationships")
    u = parse_unions(EDIT_RELATIONSHIPS_PAGE, form)
    assert u["valid_union_ids"] == ["900", "800"]
    [parents] = u["parent_unions"]
    assert parents["union_id"] == "800"
    assert parents["parents"] == "Hans Weber & Luise Weber"
    assert parents["modifier"] == "bio"
    assert parents["move_to_candidates"] == [{"union_id": "801", "label": "Berta Weber & Unknown"}]
    [marriage] = u["partner_unions"]
    assert marriage["partner"] == "Karl Schmidt"
    assert marriage["union_type"] == "spouse"
    assert marriage["marriage_date"]["year"] == "1916"
    assert marriage["marriage_location"]["city"] == "Brusque"
    assert marriage["divorce_date"] is None


async def test_ifs_unions() -> None:
    u = parse_ifs_unions(IFS_LIGHTBOX)
    assert [r["union_id"] for r in u["parent_marriage"]] == ["800"]
    assert [r["union_id"] for r in u["partner_marriage"]] == ["900", "-1"]
    assert u["ghost_marriage"][0]["label"] == "New marriage"


PROFILE_MATCHES_PAGE = """<html><body><table class="data_table"></table>
<div class="profile-matches-module"><h3>Matches</h3>
<span class="match-buttons" data-match-total="3">
<a class="match-button tree-match no-match" data-count="0" href="/search/matches?id=402&amp;src=profile">0</a>
<a class="match-button record-match" data-count="1" data-value-summary=""
   href="/fwd/myheritage?profile_id=402&amp;match_type=record&amp;src=profile">1</a>
<a class="match-button smart-match" data-count="2" data-value-summary="Adds &lt;strong&gt;child(ren)&lt;/strong&gt;."
   href="/fwd/myheritage?profile_id=402&amp;match_type=smart&amp;src=profile">2</a>
</span>
<a class="research-this-person" href="http://www.myheritage.com/research?action=query">Research this Person</a></div>
<div class="profile-matches-carousel-module expandable" data-match-count="0" style="display:none"></div>
</body></html>"""


def test_parse_profile_matches() -> None:
    m = parse_profile_page(PROFILE_MATCHES_PAGE, "https://www.geni.com/people/x/402")["matches"]
    assert m["total_pending"] == 3 and m["confirmed_count"] == 0
    assert [(p["type"], p["count"], p["adds"]) for p in m["pending"]] == [
        ("tree", 0, None), ("record", 1, None), ("smart", 2, "Adds child(ren).")]
    assert m["pending"][2]["url"] == "https://www.geni.com/fwd/myheritage?profile_id=402&match_type=smart&src=profile"
    assert "Geni Pro" in m["pending"][0]["details_access"]
    assert parse_profile_page("<html><body></body></html>", "https://www.geni.com/people/x/1")["matches"] is None


def test_parse_profile_place_of_burial_row() -> None:
    page = PROFILE_PAGE.replace("<tr><th>Gender:", "<tr><th>Place of Burial:</th><td>Old Cemetery, Brusque</td></tr>"
                                                   "<tr><th>Gender:")
    profile = parse_profile_page(page, "https://www.geni.com/people/x/100")
    assert profile["burial"]["place"] == "Old Cemetery, Brusque"
    assert profile["place_of_burial"] == "Old Cemetery, Brusque"
