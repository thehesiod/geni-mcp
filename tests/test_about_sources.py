import subprocess
import sys

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from geni_mcp_server.api import UPLOAD_DIR_ENV, GeniAPI, upload_file_info
from geni_mcp_server.client import GeniPermissionDenied
from tests.conftest import FakeHTTP, FakeResponse
from tests.fixtures import ABOUT_PAGE, CITE_FACTS_FORM, DELETABLE_RELATIONSHIPS, EDIT_BASICS_PAGE

EDIT_OK = FakeResponse(200, EDIT_BASICS_PAGE)  # permission check: the edit form loads


def _body(http: FakeHTTP) -> dict[str, list[str]]:
    [post] = [c for c in http.calls if c["method"] == "POST"]
    out: dict[str, list[str]] = {}
    for name, value in post["data"]:
        out.setdefault(name, []).append(value)
    return out | {"__url__": [post["url"]]}


async def test_update_about_round_trip(api: GeniAPI, http: FakeHTTP) -> None:
    http.responses = [FakeResponse(200, ABOUT_PAGE)]
    text = "Anna was born in Pomerania.\r\n\r\nSources:\n- Brusque civil marriage 1916"
    preview = await api.update_about("100", text, "en-US", dry_run=True)
    assert preview["endpoint"] == "POST /profile/edit_about_me/100"
    assert preview["changes"] == [{"field": "page_profile[detail_strings][en-US][about_me]",
                                   "before": "Old text.", "after": text.replace("\r\n", "\n").replace("\n", "\r\n")}]
    assert http.calls[0]["url"] == "https://www.geni.com/profile/edit_about_me_lb/100"

    http.responses = [FakeResponse(200, "<div>saved</div>")]  # lightbox POST answers 200 (302 also accepted)
    saved = await api.update_about("100", text, "en-US", dry_run=False)
    assert saved["saved"] is True
    body = _body(http)
    assert body["__url__"] == ["https://www.geni.com/profile/edit_about_me/100"]
    assert body["page_profile[detail_strings][en-US][old_about_me]"] == ["Old text."]
    assert body["authenticity_token"] == ["tok123"]


async def test_update_about_unknown_locale(api: GeniAPI, http: FakeHTTP) -> None:
    http.responses = [FakeResponse(200, ABOUT_PAGE)]
    with pytest.raises(ToolError, match="pt-BR"):
        await api.update_about("100", "x", "pt-BR", dry_run=True)


async def test_cite_source_facts(api: GeniAPI, http: FakeHTTP) -> None:
    http.responses = [FakeResponse(200, CITE_FACTS_FORM)]
    facts = [{"fact": "Date of Death", "value": "Aug 1 2007", "note": "headstone"},
             {"fact": "First Name", "value": "Otto"},
             {"fact": "Date of Marriage", "union_id": "900", "value": "9 Sep 1946"}]
    preview = await api.cite_source_facts("402", facts, source_id="6000000000000000001", dry_run=True)
    assert http.calls[0]["url"] == "https://www.geni.com/sources/facts?id=profile-402&source_id=6000000000000000001&more=1"
    assert {c["field"]: c["after"] for c in preview["changes"]} == {
        "fact_names[Date of Death][402]": "1",
        "fact_names[First Name][402]": "1",
        "fact_names[Date of Marriage][900]": "1",
        "source_citation[Date-of-Death][402][value]": "Aug 1 2007",
        "source_citation[Date-of-Death][402][note]": "headstone",
        "source_citation[First-Name][402][en-US][value]": "Otto",
        "source_citation[Date-of-Marriage][900][value]": "9 Sep 1946",
    }

    http.responses = [FakeResponse(200, "ok")]
    await api.cite_source_facts("402", facts, source_id="6000000000000000001", dry_run=False)
    body = _body(http)
    assert body["__url__"] == ["https://www.geni.com/sources/add_source_citation"]
    assert body["fact_names[Date of Birth][402]"] == ["1"]  # already-cited fact kept
    assert body["source_id"] == ["6000000000000000001"]


async def test_cite_unknown_fact_lists_choices(api: GeniAPI, http: FakeHTTP) -> None:
    http.responses = [FakeResponse(200, CITE_FACTS_FORM)]
    with pytest.raises(ToolError, match="Date of Birth"):
        await api.cite_source_facts("402", [{"fact": "Date of Christening"}], source_id="77", dry_run=True)
    assert "/sources/facts?id=profile-402&source_id=77" in http.calls[0]["url"]


async def test_add_source_document_dry_run_validates_facts(api: GeniAPI, http: FakeHTTP) -> None:
    plan = await api.add_source_document("100", "Cert", "Text", [{"fact": "Date of Birth"}], dry_run=True)
    assert plan["dry_run"] is True and http.calls == []
    with pytest.raises(ToolError, match="union_id"):
        await api.add_source_document("100", "Cert", "Text", [{"fact": "Date of Marriage"}], dry_run=True)
    with pytest.raises(ToolError, match="unknown fact"):
        await api.add_source_document("100", "Cert", "Text", [{"fact": "Date of Christening"}], dry_run=True)


async def test_add_source_document_creates_saves_and_cites(api: GeniAPI, http: FakeHTTP) -> None:
    page = '<script>Tr8n.csrfToken = "tok999";</script>'
    loc = "/documents/upload_response?origin=citations_lb&response=%7B%22documents%22%3A%22777%22%2C%22edit%22%3Atrue%7D"
    form = CITE_FACTS_FORM.replace("[402]", "[100]").replace('value="402"', 'value="100"')
    http.responses = [
        FakeResponse(200, page),                         # csrf token page
        FakeResponse(302, "", {"location": loc}),        # create
        FakeResponse(302, "", {"location": "/documents/view?doc_id=777"}),  # save content (live answers 302)
        FakeResponse(200, form),                         # /sources/facts form for the new doc
        FakeResponse(200, "ok"),                         # add_source_citation
    ]
    out = await api.add_source_document("100", "Cert", "Line 1\r\nLine 2",
                                        [{"fact": "Date of Death", "value": "1 Aug 2007"}], dry_run=False)
    assert out["doc_id"] == "777" and out["citation"]["saved"] is True
    methods_urls = [(c["method"], c["url"].split("?")[0]) for c in http.calls]
    assert methods_urls == [
        ("GET", "https://www.geni.com/account_settings/profile_privacy"),
        ("POST", "https://www.geni.com/documents/create/profile-100"),
        ("POST", "https://www.geni.com/documents/save_document_content"),
        ("GET", "https://www.geni.com/sources/facts"),
        ("POST", "https://www.geni.com/sources/add_source_citation"),
    ]
    assert dict(http.calls[1]["data"]) == {"authenticity_token": "tok999", "document[profiles][]": "100",
                                           "document[title]": "Cert"}
    assert dict(http.calls[2]["data"])["document[content]"] == "Line 1\nLine 2"
    assert "source_id=777" in http.calls[3]["url"]


async def test_hide_source_conflicts(api: GeniAPI, http: FakeHTTP) -> None:
    plan = await api.hide_source_conflicts("402", "6000000000000000001", ["70000001"], unhide=False, dry_run=True)
    assert plan["action"] == "hide" and http.calls == []

    page = '<script>Tr8n.csrfToken = "t9"; G.User = {\n  id : "317", user_id  : "555001",\n  name: "A"};</script>'
    http.responses = [FakeResponse(200, page),
                      FakeResponse(200, '{"counts": {"hidden": 0, "ignored": 0}, "unhidden_or_unignored_id": 70000001}')]
    out = await api.hide_source_conflicts("402", "6000000000000000001", ["70000001"], unhide=True, dry_run=False)
    assert out["saved"] is True and out["counts"] == {"hidden": 0, "ignored": 0}
    post = http.calls[-1]
    assert post["url"] == "https://www.geni.com/sources/hide_unhide_or_ignore_inconsistencies_or_sources"
    assert post["data"] == [("authenticity_token", "t9"), ("inconsistencies[]", "70000001"), ("profile", "402"),
                            ("source", "6000000000000000001"), ("user", "555001"), ("action_name", "unhide")]


async def test_unhide_refuses_hidden_for_all(api: GeniAPI, http: FakeHTTP) -> None:
    page = '<script>Tr8n.csrfToken = "t9"; G.User = { user_id : "555001" };</script>'
    http.responses = [FakeResponse(200, page), FakeResponse(200, '{"notify_hidden_or_ignored_for_all": true}')]
    with pytest.raises(ToolError, match="ALL users"):
        await api.hide_source_conflicts("402", "77", ["1"], unhide=True, dry_run=False)
    with pytest.raises(ToolError, match="inconsistency_ids"):
        await api.hide_source_conflicts("402", "77", [], unhide=False, dry_run=True)


async def test_remove_relationships_dry_run_then_verified_save(api: GeniAPI, http: FakeHTTP) -> None:
    http.responses = [EDIT_OK, FakeResponse(200, DELETABLE_RELATIONSHIPS)]
    preview = await api.remove_relationships("402", ["800"], dry_run=True)
    assert preview["remove"] == [{"union_id": "800", "role": "child",
                                  "label": "Parents: Karl Schmidt (1876 - 1959) & Anna (Weber) Schmidt (1884 - 1948)"}]
    assert [c["union_id"] for c in preview["keep"]] == ["900"] and "warning" not in preview
    assert http.calls[0]["url"].endswith("/profile/edit_basics/402")
    assert http.calls[1]["params"] == {"id": "402", "ignore_split": "false"}

    after = DELETABLE_RELATIONSHIPS.replace("<li id='800_child'>", "<li id='x'>")
    http.responses = [FakeResponse(200, DELETABLE_RELATIONSHIPS), FakeResponse(200, '<script>Tr8n.csrfToken = "t1";</script>'),
                      FakeResponse(200, "<div/>"), FakeResponse(200, after)]
    saved = await api.remove_relationships("402", ["800"], dry_run=False)
    post = [c for c in http.calls if c["method"] == "POST"][0]
    assert post["url"] == "https://www.geni.com/profile_actions/delete_relationships?id=402&uids=800"
    assert post["data"] == [("authenticity_token", "t1")]
    assert saved["saved"] is True


async def test_remove_relationships_guards(api: GeniAPI, http: FakeHTTP) -> None:
    http.responses = [EDIT_OK, FakeResponse(200, DELETABLE_RELATIONSHIPS)]
    with pytest.raises(ToolError, match="not removable"):
        await api.remove_relationships("402", ["777"], dry_run=True)
    http.responses = [FakeResponse(200, DELETABLE_RELATIONSHIPS)]
    preview = await api.remove_relationships("402", ["800", "900"], dry_run=True)
    assert "split off the tree" in preview["warning"]


async def test_remove_relationships_detects_silent_failure(api: GeniAPI, http: FakeHTTP) -> None:
    http.responses = [EDIT_OK, FakeResponse(200, DELETABLE_RELATIONSHIPS),
                      FakeResponse(200, '<script>Tr8n.csrfToken = "t1";</script>'),
                      FakeResponse(200, "<div class='flash_error'>Not allowed</div>"),
                      FakeResponse(200, DELETABLE_RELATIONSHIPS)]
    with pytest.raises(ToolError, match=r"did NOT remove \['800'\].*Not allowed"):
        await api.remove_relationships("402", ["800"], dry_run=False)


ERROR_PAGE = ("<html><body><div id='errorExplanation'><h1>Error</h1>"
              "You don't have permission to view this page</div></body></html>")


async def test_remove_relationships_refuses_profile_you_dont_manage(api: GeniAPI, http: FakeHTTP) -> None:
    # Geni lists a claimed profile's connections (and serves edit_relationships) to anyone, but refuses edit_basics.
    http.responses = [FakeResponse(302, "", {"location": "https://www.geni.com/error"}), FakeResponse(200, ERROR_PAGE)]
    for dry_run in (True, False):
        with pytest.raises(ToolError, match=r"claimed or managed by someone else.*permission to view this page"):
            await api.remove_relationships("402", ["800"], dry_run=dry_run)
        http.responses = [FakeResponse(302, "", {"location": "/error"}), FakeResponse(200, ERROR_PAGE)]
    assert not [c for c in http.calls if c["method"] == "POST"]


async def test_post_redirected_to_error_page_raises(api: GeniAPI, http: FakeHTTP) -> None:
    http.responses = [FakeResponse(302, "", {"location": "https://www.geni.com/error"})]
    with pytest.raises(GeniPermissionDenied, match="refused the save"):
        await api.client.post_form("/profile/edit_basics/402", [("authenticity_token", "t")])


DOC_EDIT_FORM = """<form id="edit_document_form" action="/documents/update_document?doc_id=555" method="post">
<input type="hidden" name="_method" value="put"><input type="hidden" name="authenticity_token" value="tok999">
<input type="hidden" name="doc_id" value="555"><input type="hidden" name="id" value="profile-100">
<input type="hidden" name="lightbox" value="true">
<input type="text" name="document[title]" value="scan.jpg">
<select name="document[collection]"><option value="" selected>Choose Collection</option>
<option value="6000000008319205205">Death</option></select>
<textarea name="document[description]"></textarea></form>"""


@pytest.fixture
def upload_dir(tmp_path, monkeypatch):
    root = tmp_path / "genealogy"
    root.mkdir()
    monkeypatch.setenv(UPLOAD_DIR_ENV, str(root))
    return root


async def test_upload_document_file_dry_run_and_validation(api: GeniAPI, http: FakeHTTP, upload_dir) -> None:
    scan = upload_dir / "scan.jpg"
    scan.write_bytes(b"\xff\xd8\xff" + b"0" * 97)
    plan = await api.upload_document_file("100", str(scan), "Óbito", "Termo 8.7", [{"fact": "Date of Death"}], dry_run=True)
    assert (plan["size_bytes"], plan["content_type"], plan["attaches_to"]) == (100, "image/jpeg", ["profile-100"])
    assert http.calls == []
    (doc := upload_dir / "x.docx").write_text("x")
    with pytest.raises(ToolError, match="unsupported file type"):
        await api.upload_document_file("100", str(doc), "t", "", [], dry_run=True)
    with pytest.raises(ToolError, match="file not found"):
        await api.upload_document_file("100", str(upload_dir / "missing.pdf"), "t", "", [], dry_run=True)


async def test_upload_document_file_uploads_waits_and_edits(api: GeniAPI, http: FakeHTTP, upload_dir, monkeypatch) -> None:
    monkeypatch.setattr("geni_mcp_server.api.DOC_POLL_SECONDS", 0)
    scan = upload_dir / "scan.pdf"
    scan.write_bytes(b"%PDF-1.4")
    loc = ("/documents/upload_response?origin=citations_lb&response="
           "%7B%22documents%22%3A%22555%22%2C%22processing%22%3Atrue%7D")
    http.responses = [
        FakeResponse(200, '<script>Tr8n.csrfToken = "tok999";</script>'),   # csrf token page
        FakeResponse(302, "", {"location": loc}),                            # multipart upload
        FakeResponse(200, '{"pending": ["555"]}'),                           # still processing
        FakeResponse(200, '{"pending": []}'),                                # done
        FakeResponse(200, DOC_EDIT_FORM),                                    # edit form
        FakeResponse(200, ""),                                               # update_document
    ]
    out = await api.upload_document_file("100", str(scan), "Óbito Anna", "Line 1\nLine 2", [], dry_run=False)
    assert out["doc_id"] == "555" and out["saved"] is True
    upload = http.calls[1]
    assert upload["url"] == "https://www.geni.com/document_upload/upload/profile-100?origin=citations_lb"
    assert "multipart" in upload and "data" not in upload
    assert http.calls[2]["params"] == {"docs[]": "555"}
    assert http.calls[4]["url"].startswith("https://www.geni.com/documents/edit?doc_id=555&id=profile-100")
    update = dict(http.calls[5]["data"])
    assert http.calls[5]["url"] == "https://www.geni.com/documents/update_document?doc_id=555"
    assert update["document[title]"] == "Óbito Anna" and update["document[description]"] == "Line 1\r\nLine 2"
    assert update["_method"] == "put"


async def test_upload_document_file_refused(api: GeniAPI, http: FakeHTTP, upload_dir) -> None:
    scan = upload_dir / "scan.png"
    scan.write_bytes(b"\x89PNG\r\n\x1a\n")
    loc = "/documents/upload_response?response=%7B%22error%22%3Atrue%2C%22response%22%3A%22File+too+large%22%7D"
    http.responses = [FakeResponse(200, '<script>Tr8n.csrfToken = "t";</script>'), FakeResponse(302, "", {"location": loc})]
    with pytest.raises(ToolError, match="File too large"):
        await api.upload_document_file("100", str(scan), "t", "", [], dry_run=False)


async def test_upload_file_info_guards(upload_dir, tmp_path, monkeypatch) -> None:
    (ok := upload_dir / "sub" / "headstone.webp").parent.mkdir()
    ok.write_bytes(b"RIFF\x00\x00\x00\x00WEBPVP8 ")
    assert upload_file_info(str(ok))[1:] == ("image/webp", 16)

    (outside := tmp_path / "taxes.pdf").write_bytes(b"%PDF-1.7")
    with pytest.raises(ToolError, match="only files inside the upload folder"):
        upload_file_info(str(outside))
    with pytest.raises(ToolError, match="only files inside"):
        upload_file_info(str(upload_dir / ".." / "taxes.pdf"))

    (fake := upload_dir / "record.pdf").write_bytes(b"MZ\x90\x00 not a pdf")
    with pytest.raises(ToolError, match="does not look like application/pdf"):
        upload_file_info(str(fake))
    (renamed := upload_dir / "photo.jpg").write_bytes(b"\x89PNG\r\n\x1a\n")
    with pytest.raises(ToolError, match="does not look like image/jpeg"):
        upload_file_info(str(renamed))

    monkeypatch.setenv(UPLOAD_DIR_ENV, str(tmp_path / "nope"))
    with pytest.raises(ToolError, match="does not exist"):
        upload_file_info(str(ok))


async def test_upload_file_info_rejects_symlink(upload_dir, tmp_path) -> None:
    (outside := tmp_path / "taxes.pdf").write_bytes(b"%PDF-1.7")
    link = upload_dir / "link.pdf"
    try:
        link.symlink_to(outside)
    except OSError:
        pytest.skip("creating symlinks needs Developer Mode/admin on Windows")
    with pytest.raises(ToolError, match="symlink/junction"):
        upload_file_info(str(link))


@pytest.mark.skipif(sys.platform != "win32", reason="NTFS junctions are Windows-only")
async def test_upload_file_info_rejects_junction(upload_dir, tmp_path) -> None:
    (private := tmp_path / "private").mkdir()
    (private / "taxes.pdf").write_bytes(b"%PDF-1.7")
    subprocess.run(["cmd", "/c", "mklink", "/J", str(upload_dir / "j"), str(private)], check=True, capture_output=True)
    with pytest.raises(ToolError, match="symlink/junction"):
        upload_file_info(str(upload_dir / "j" / "taxes.pdf"))



DOC_DETAILS_FORM = """<form id="edit_document_form" action="/documents/update_document?doc_id=555" method="post">
<input type="hidden" name="_method" value="put"><input type="hidden" name="authenticity_token" value="tok">
<input type="hidden" name="doc_id" value="555"><input type="hidden" name="lightbox" value="true">
<input type="text" name="document[title]" value="Batismo — AI transcript only">
<input type="hidden" name="document[month]" value=""><input type="hidden" name="document[day]" value="">
<input type="hidden" name="document[year]" value=""><input type="hidden" name="document[circa]" value="false">
<input type="checkbox" name="document[circa]" value="true">
<textarea name="document[description]">Old desc</textarea></form>"""
DOC_CONTENT_FORM = """<form id="document_content_form" action="/documents/save_document_content" method="post">
<input type="hidden" name="authenticity_token" value="tok"><input type="hidden" name="document[id]" value="555">
<textarea name="document[content]">Padrinho: José</textarea></form>"""


async def test_update_document_details_and_content(api: GeniAPI, http: FakeHTTP) -> None:
    http.responses = [FakeResponse(200, DOC_DETAILS_FORM), FakeResponse(200, DOC_CONTENT_FORM)]
    preview = await api.update_document("555", title="Batismo — original image read 2026-11-30", description=None,
                                        content="Padrinho: João", date={"day": 3, "month": 5, "year": 1931},
                                        dry_run=True)
    assert {c["field"]: c["after"] for c in preview["changes"]} == {
        "document[title]": "Batismo — original image read 2026-11-30", "document[day]": "3",
        "document[month]": "5", "document[year]": "1931", "document[content]": "Padrinho: João"}
    assert http.calls[0]["url"].startswith("https://www.geni.com/documents/edit?doc_id=555")
    assert http.calls[1]["url"].startswith("https://www.geni.com/documents/view_and_edit_lightbox?document=555")

    http.responses = [FakeResponse(200, ""), FakeResponse(200, "")]  # forms cached: only the two POSTs
    saved = await api.update_document("555", title="Batismo — original image read 2026-11-30", description=None,
                                      content="Padrinho: João", date={"day": 3, "month": 5, "year": 1931},
                                      dry_run=False)
    assert saved["saved"] is True
    posts = [c for c in http.calls if c["method"] == "POST"]
    assert [p["url"] for p in posts] == ["https://www.geni.com/documents/update_document?doc_id=555",
                                         "https://www.geni.com/documents/save_document_content"]
    assert dict(posts[0]["data"])["document[description]"] == "Old desc"  # untouched field round-tripped
    assert dict(posts[1]["data"])["document[content]"] == "Padrinho: João"


async def test_update_document_skips_unchanged_form_and_guards(api: GeniAPI, http: FakeHTTP) -> None:
    with pytest.raises(ToolError, match="nothing to change"):
        await api.update_document("555", title=None, description=None, content=None, date=None, dry_run=True)
    http.responses = [FakeResponse(200, DOC_DETAILS_FORM), FakeResponse(200, DOC_CONTENT_FORM), FakeResponse(200, "")]
    await api.update_document("555", title="Batismo — AI transcript only", description=None,
                              content="Padrinho: João", date=None, dry_run=False)
    assert [c["url"] for c in http.calls if c["method"] == "POST"] == [
        "https://www.geni.com/documents/save_document_content"]  # details unchanged → not posted
    http.responses = [FakeResponse(200, "<div>uploaded file viewer</div>")]
    with pytest.raises(ToolError, match="no editable text content"):
        await api.update_document("556", title=None, description=None, content="x", date=None, dry_run=True)
