import pytest
from mcp.server.mcpserver.exceptions import ToolError

from geni_mcp_server.api import GeniAPI
from geni_mcp_server.parsers import (
    fold,
    parse_discussion,
    parse_discussion_list,
    parse_project_collaborators,
    parse_project_page,
    parse_project_profiles,
    parse_project_search,
)
from tests.conftest import FakeHTTP, FakeResponse


def _project_page(join: bool) -> str:
    join_link = '<a href="https://www.geni.com/project-10/join_lb" class="lbOn">Join Project</a>' if join else ""
    return f"""<html><body>{join_link}
<div lang='en-US' class='project-name-locale'><h1 itemprop='name'>Germans in Brusque</h1></div>
<div lang='pt-BZ' class='project-name-locale' style='display:none'><h1 itemprop='name'>Alemães em Brusque</h1></div>
<span itemprop="datePublished" content="2012-02-22T17:24:18-08:00"/><span itemprop="dateModified" content="2026-12-01T14:26:22-08:00"/>
<div class="module project-show-side-menu"><ul>
<li><a href="https://www.geni.com/discussions?discussion_type=project-10" class="strong">20+ Project Discussions</a></li>
<li><a href="https://www.geni.com/projects/Germans-in-Brusque/people/10" class="strong">1,234 Project Profiles</a></li>
<li><a href="https://www.geni.com/projects/Germans-in-Brusque/collaborators/10" class="strong">7 Project Collaborators</a></li>
</ul></div>
<div id="display_tags"><ul class="tag_list" id="project_display_list"><li data-tag="Brusque"><a>Brusque</a></li>
<li data-tag="Santa_Catarina"><a>Santa Catarina</a></li></ul></div>
<div class="module xlengthy" id="related_projects_container"><h4>Related Projects</h4>
<a href="https://www.geni.com/projects/Blumenau/11">Blumenau</a><a href="//www.geni.com/projects/Blumenau/11">Blumenau</a>
<a href="https://www.geni.com/projects/Germans-in-Brusque/10">self</a></div>
<div class="module profile_module"><h4>Top Surnames</h4><div class="bd"><a href="/surnames/mohr">Mohr</a>,
<a href="#">16 others</a> <a href="/surnames/wiese">Wiese</a></div></div>
<div id="project-description"><div lang='en-US' class='project-description-locale'><p>Germans who settled</p><p>in Brusque.</p></div></div>
<form action="https://www.geni.com/project-10/update" class="edit_form" method="post">
<input name="_method" type="hidden" value="put" /><input name="authenticity_token" type="hidden" value="tok" /></form>
<script>Tr8n.csrfToken = "tok";</script></body></html>"""


_PEOPLE_ROW = """<tr class="list_row profile-decoration desktop" data-deceased="{dec}" data-privacy="{priv}" data-profile-id="{pid}">
<td class="name_about-area name desktop"><div><p class="strong mbn"><a href="/people/x/{pid}">{name}</a>
<span class="quiet small" dir="ltr">(1850 - 1910)</span></p><p class="small">"{aka}"</p></div></td>
<td class="date_added_to_project-area small desktop"> 10/22/2026 </td></tr>"""
PEOPLE = ("<html><body><div class='pagination'>21-40 of 41 people</div><table>"
          + _PEOPLE_ROW.format(dec="true", priv="public", pid=501, name="João Conceição Mohr", aka="Joao")
          + _PEOPLE_ROW.format(dec="true", priv="master", pid=502, name="Anna Wiese", aka="Ana")
          + "</table></body></html>")
COLLABORATORS = """<html><body><div class="pagination_ft">1-20 of 7 people</div><table>
<tr class="profile-decoration project-collaborators-profile" data-profile-id="901"><td class="name_cell">
<span class="strong"><a href="/people/Carla/901">Carla (Curadora)</a> <i class="geni-tag pro-tag">PRO</i>
<i class="geni-tag curator-tag" title="Geni Curator">C</i></span></td></tr>
<tr class="profile-decoration project-collaborators-profile" data-profile-id="902"><td class="name_cell">
<span class="strong"><a href="/people/Ivo/902">Ivo</a></span></td></tr></table></body></html>"""


def _profile(pid: str, deceased: bool, privacy: str) -> str:
    return (f"<html><head><title>Geni - P{pid}</title></head><body><h1 itemprop='name'>Person {pid}</h1>"
            f"<div class='profile-decoration' data-profile-id='{pid}' data-deceased='{str(deceased).lower()}' "
            f"data-privacy='{privacy}'></div></body></html>")


SEARCH = """<html><body><div>1-25 of 69 projects</div><ul>
<li id="project_7439" class="module media"><div class="bd"><h4 itemprop="name">
<a href="https://www.geni.com/projects/Portal-Brasil/7439" itemprop="about">Portal Brasil</a></h4>
<p class="quiet" itemprop="description">Country portal</p>
<div class="small project-tag-list"><ul class="tag_list"><li data-tag="Brasil"><a>Brasil</a></li></ul></div></div></li>
</ul></body></html>"""
DISCUSSIONS = """<html><body><div class="discussion_index_row unread" itemprop="itemListElement">
<div class="discussion_creator"><div itemprop="author"><a href="/people/Paulo/601" itemprop="url"><span>Paulo</span></a></div></div>
<div class="discussion_index_col discussion_topic" content="Administradores, Coordenadores" itemprop="headline">
<a href="/discussions/235618">Administradores, Coorde...</a></div>
<div class="discussion_index_col discussion_message_count" itemprop="commentCount"><div>3</div></div>
<div class="discussion_index_col discussion_last_message"><a href="/discussions/235618?msg=1">"Sim..."</a>
<div class="small mts" content="2021-08-14T08:44:48-07:00" itemprop="datePublished">Aug 14</div></div></div>
<a href="/discussions?discussion_type=project-10&amp;page=3">3</a></body></html>"""
THREAD = """<html><body><h1>Administradores</h1>
<div class="strong em" title="This discussion was started the X project discussion page">
<a href="https://www.geni.com/projects/Germans-in-Brusque/10">Germans in Brusque</a></div>
<div id="paged_content"><div class="pagination_hd">Showing all 1 posts</div>
<div id="message_thread"><div class="message-row first-message"><div class="message-author-name">
<div itemprop="author"><a href="/people/Paulo/601">Paulo</a></div>
<div itemprop="datePublished" content="2021-08-14T07:19:48-07:00">8/14/2021</div></div>
<div class="message-body" id="message_body_1494518"><p>Line one<br />line two</p></div></div></div></div></body></html>"""


def test_project_parsers() -> None:
    page = parse_project_page(_project_page(join=True), "https://www.geni.com/projects/Germans-in-Brusque/10")
    assert page | {"descriptions": None} == page | {
        "project_id": "10", "slug": "Germans-in-Brusque", "name": "Germans in Brusque",
        "names": {"en-US": "Germans in Brusque", "pt-BZ": "Alemães em Brusque"}, "tags": ["Brusque", "Santa_Catarina"],
        "counts": {"Project Discussions": "20+", "Project Profiles": "1,234", "Project Collaborators": "7"},
        "top_surnames": ["Mohr", "Wiese"], "is_collaborator": False, "descriptions": None,
        "related_projects": [{"project_id": "11", "slug": "Blumenau", "url": "https://www.geni.com/projects/Blumenau/11",
                              "name": "Blumenau"}]}
    assert page["descriptions"] == {"en-US": "Germans who settled\nin Brusque."}
    assert parse_project_page(_project_page(join=False), "https://www.geni.com/projects/G/10")["is_collaborator"]

    search = parse_project_search(SEARCH)
    assert search["range"] == {"first": 1, "last": 25, "total": 69}
    assert search["items"][0] | {"tags": ["Brasil"]} == search["items"][0]
    assert (search["items"][0]["project_id"], search["items"][0]["description"]) == ("7439", "Country portal")

    people = parse_project_profiles(PEOPLE)
    assert people["range"] == {"first": 21, "last": 40, "total": 41}
    assert people["profiles"][0] == {"id": "501", "name": "João Conceição Mohr", "url": "https://www.geni.com/people/x/501",
                                     "deceased": True, "privacy": "public", "lifespan": "(1850 - 1910)",
                                     "aka": '"Joao"', "added_to_project": "10/22/2026"}

    collab = parse_project_collaborators(COLLABORATORS)
    assert [(c["id"], c["curator"], c["pro"]) for c in collab["collaborators"]] == [("901", True, True),
                                                                                   ("902", False, False)]

    listing = parse_discussion_list(DISCUSSIONS)
    assert listing["last_page_seen"] == 3
    assert listing["discussions"][0] | {"author": None} == {
        "discussion_id": "235618", "topic": "Administradores, Coordenadores", "author": None, "messages": 3,
        "last_message": {"excerpt": '"Sim..."', "date": "2021-08-14T08:44:48-07:00"}}

    thread = parse_discussion(THREAD, "https://www.geni.com/discussions/235618")
    assert (thread["discussion_id"], thread["title"], thread["showing"]) == ("235618", "Administradores",
                                                                             "Showing all 1 posts")
    assert thread["posted_on"]["name"] == "Germans in Brusque"
    assert thread["messages"] == [{"message_id": "1494518", "author": thread["messages"][0]["author"],
                                   "date": "2021-08-14T07:19:48-07:00", "text": "Line one\nline two"}]
    assert fold("Conceição") == "conceicao"


async def test_get_project_resolves_slug_and_flags_curators(api: GeniAPI, http: FakeHTTP) -> None:
    http.responses = [FakeResponse(302, "", {"location": "/projects/Germans-in-Brusque/10"}),
                      FakeResponse(200, _project_page(join=True)), FakeResponse(200, COLLABORATORS)]
    project = await api.get_project("10")
    assert [c["id"] for c in project["curators_on_page_1"]] == ["901"]
    assert http.calls[0]["url"] == "https://www.geni.com/project-10"
    assert http.calls[2]["url"] == "https://www.geni.com/projects/Germans-in-Brusque/collaborators/10"

    http.responses = [FakeResponse(200, PEOPLE)]  # slug cached → one read
    result = await api.project_profiles("10", page=2, pages=1, surname="conceicao mohr")
    assert [p["id"] for p in result["profiles"]] == ["501"]
    assert http.calls[-1]["url"] == "https://www.geni.com/projects/Germans-in-Brusque/people/10"
    assert http.calls[-1]["params"] == {"page": "2"}
    with pytest.raises(ToolError, match="pages must be"):
        await api.project_profiles("10", page=1, pages=6, surname=None)


async def test_add_profile_to_project_guards_and_save(api: GeniAPI, http: FakeHTTP) -> None:
    http.responses = [FakeResponse(302, "", {"location": "/projects/Germans-in-Brusque/10"}),
                      FakeResponse(200, _project_page(join=True))]
    with pytest.raises(ToolError, match="not a collaborator"):
        await api.add_profiles_to_project("10", ["501"], dry_run=True)

    http.responses = [FakeResponse(200, _project_page(join=False)), FakeResponse(200, _profile("501", False, "public"))]
    with pytest.raises(ToolError, match="living or its status is unknown"):
        await api.add_profiles_to_project("10", ["501"], dry_run=True)

    http.responses = [FakeResponse(200, _project_page(join=False)), FakeResponse(200, _profile("503", True, "private"))]
    with pytest.raises(ToolError, match="only public profiles"):
        await api.add_profiles_to_project("10", ["503"], dry_run=True)

    http.responses = [FakeResponse(200, _project_page(join=False)), FakeResponse(200, _profile("502", True, "master"))]
    plan = await api.add_profiles_to_project("10", ["502"], dry_run=True)
    assert plan["add_profiles"] == [{"id": "502", "name": "Person 502", "privacy": "master", "deceased": True}]
    assert not [c for c in http.calls if c["method"] == "POST"]

    http.responses = [FakeResponse(200, _project_page(join=False)), FakeResponse(200, _profile("502", True, "master")),
                      FakeResponse(302, "", {"location": "https://www.geni.com/projects/Germans-in-Brusque/10"})]
    saved = await api.add_profiles_to_project("10", ["502"], dry_run=False)
    assert saved["saved"] is True
    [post] = [c for c in http.calls if c["method"] == "POST"]
    assert post["url"] == "https://www.geni.com/project-10/update"
    assert post["data"] == [("_method", "put"), ("authenticity_token", "tok"), ("project[tagged_profiles][]", "502")]


async def test_third_party_text_is_labelled_untrusted(api: GeniAPI, http: FakeHTTP) -> None:
    http.responses = [FakeResponse(200, THREAD), FakeResponse(200, DISCUSSIONS), FakeResponse(200, SEARCH)]
    for result in (await api.discussion("235618", 1), await api.project_discussions("10", 1),
                   await api.search_projects("Brusque")):
        assert "other Geni users" in result["untrusted_content"]
