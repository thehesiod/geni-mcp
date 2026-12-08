import io
import os
import zipfile
from pathlib import Path

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from geni_mcp_server import api as api_mod
from geni_mcp_server.api import GeniAPI
from tests.conftest import FakeHTTP, FakeResponse

EXPORT_PAGE = """<html><body><script>Tr8n.csrfToken = "tok";</script>
<form id="gedcom-export-form" action="/gedcom/request_export" method="get"><input type="hidden" name="id" value="100">
<input type="radio" name="walk" value="BloodTree" checked><input type="radio" name="walk" value="Forest">
<input name="max_profiles" value="716"></form>
<script>var exportLimit = 716;</script></body></html>"""
PENDING = "<html><body>Your GEDCOM file is being created. When it is ready, an email …</body></html>"
READY = "<html><body>Your GEDCOM file is ready. <a href='/gedcom/request_download?task_id=55'>Download</a></body></html>"
REQUEST_DL = ("<html><head><meta http-equiv=\"refresh\" content=\"0;url=/download/task/55\"></head><body>"
              "If it has not started, you may <a href='/download/task/55'>click to download</a>.</body></html>")
# In-progress page as Geni renders it: progress bar + websocket subscription, no "being created" needed.
PROGRESS = ("<html><body><div id='export-progress'></div><script>G.Hermes.subscribe(\"task:55\", false, "
            "function(e, data){})</script></body></html>")
UNKNOWN = ("<html><body><span class='error' style='display: none'>!</span><noscript><div id='flash_error'>Geni requires "
           "JavaScript!</div></noscript><h2>This export has expired</h2></body></html>")
NOT_FOUND = "<html><body><noscript>Geni requires JavaScript!</noscript><h2>Your GEDCOM file is not found</h2></body></html>"
GED = b"\xef\xbb\xbf0 HEAD\n0 @I100@ INDI\n1 RFN geni:100\n0 @I101@ INDI\n0 @F9@ FAM\n0 TRLR\n"


def _zip(data: bytes) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("export-geni.ged", data)
    return buf.getvalue()


@pytest.fixture
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv(api_mod.UPLOAD_DIR_ENV, str(tmp_path))
    monkeypatch.setattr(api_mod, "GEDCOM_POLL_SECONDS", 0)
    monkeypatch.setattr(api_mod, "GEDCOM_DOWNLOAD_RETRY_SECONDS", 0)
    return tmp_path


class Binary(FakeResponse):
    @property
    def content(self) -> bytes:
        return self.body

    body: bytes = b""


async def test_export_gedcom_end_to_end(api: GeniAPI, http: FakeHTTP, root: Path) -> None:
    dl = Binary(200, "", {"content-type": "application/octet-stream"})
    dl.body = _zip(GED)
    http.responses = [
        FakeResponse(200, EXPORT_PAGE),
        FakeResponse(302, "", {"location": "/gedcom/download?task_id=55"}), FakeResponse(200, PENDING),
        FakeResponse(200, PROGRESS), FakeResponse(200, READY), FakeResponse(200, REQUEST_DL), dl,
    ]
    out = await api.export_gedcom("100", "ancestors", str(root / "tree-data"), max_profiles=300)
    assert out["status"] == "ready" and out["task_id"] == "55" and (out["indi"], out["fam"]) == (2, 1)
    assert out["account_export_limit"] == 716 and out["max_profiles"] == 300
    assert Path(out["path"]).read_bytes() == GED and Path(out["path"]).parent == root / "tree-data"
    req = http.calls[1]
    assert req["url"].endswith("/gedcom/request_export") and req["params"]["walk"] == "Ancestors"
    assert req["params"]["max_profiles"] == "300" and req["params"]["destination"] == "Default"
    assert http.calls[-2]["url"].endswith("/gedcom/request_download") and http.calls[-2]["params"] == {"task_id": "55"}
    assert http.calls[-1]["url"].endswith("/download/task/55")


async def test_export_gedcom_download_404_names_task(api: GeniAPI, http: FakeHTTP, root: Path) -> None:
    http.responses = [FakeResponse(200, READY), FakeResponse(200, REQUEST_DL)] + [FakeResponse(404, "<html>Not found</html>")] * 3
    with pytest.raises(ToolError, match=r"task 55 is ready but downloading /download/task/55 failed.*task_id=55"):
        await api.export_gedcom("100", "forest", str(root), task_id="55")
    assert [c["url"].endswith("/download/task/55") for c in http.calls].count(True) == api_mod.GEDCOM_DOWNLOAD_TRIES


async def test_export_gedcom_retries_download_404_after_ready(api: GeniAPI, http: FakeHTTP, root: Path) -> None:
    # The zip can 404 for a few seconds after the page says ready; one call should still succeed.
    dl = Binary(200, "", {"content-type": "application/octet-stream"})
    dl.body = _zip(GED)
    http.responses = [FakeResponse(200, READY), FakeResponse(200, REQUEST_DL), FakeResponse(404, "<html>Not found</html>"),
                      FakeResponse(404, "<html>Not found</html>"), dl]
    out = await api.export_gedcom("100", "forest", str(root), task_id="55")
    assert out["status"] == "ready" and out["indi"] == 2


async def test_export_gedcom_download_500_not_retried(api: GeniAPI, http: FakeHTTP, root: Path) -> None:
    http.responses = [FakeResponse(200, READY), FakeResponse(200, REQUEST_DL), FakeResponse(500, "boom")]
    with pytest.raises(ToolError, match="HTTP 500"):
        await api.export_gedcom("100", "forest", str(root), task_id="55")
    assert len(http.calls) == 3


async def test_export_gedcom_unknown_page_reports_its_heading(api: GeniAPI, http: FakeHTTP, root: Path) -> None:
    http.responses = [FakeResponse(200, UNKNOWN)]
    with pytest.raises(ToolError, match="neither ready nor in progress: This export has expired") as e:
        await api.export_gedcom("100", "forest", str(root), task_id="55")
    assert "JavaScript" not in str(e.value) and "!" not in str(e.value)


async def test_export_gedcom_refuses_paths_outside_root(api: GeniAPI, root: Path, tmp_path_factory) -> None:
    other = tmp_path_factory.mktemp("elsewhere")
    with pytest.raises(ToolError, match="out_dir must be a folder inside"):
        await api.export_gedcom("100", "forest", str(other), task_id="55")
    with pytest.raises(ToolError, match="out_dir must be a folder inside"):
        await api.export_gedcom("100", "forest", str(root / ".." / "x"), task_id="55")


async def test_export_gedcom_not_allowed_for_profile(api: GeniAPI, http: FakeHTTP, root: Path) -> None:
    http.responses = [FakeResponse(200, EXPORT_PAGE.replace('value="100"', 'value="999"'))]
    with pytest.raises(ToolError, match="only exports from profiles this account added"):
        await api.export_gedcom("100", "forest", str(root))


async def test_export_gedcom_pending_returns_task(api: GeniAPI, http: FakeHTTP, root: Path) -> None:
    http.responses = [FakeResponse(200, PENDING)] * 50
    out = await api.export_gedcom("100", "forest", str(root), task_id="55", wait_minutes=0)
    assert out["status"] == "pending" and out["task_id"] == "55"


async def test_export_gedcom_polls_through_early_not_found(api: GeniAPI, http: FakeHTTP, root: Path) -> None:
    # A new task's page says "not found" until it registers; within the grace period that means keep polling.
    dl = Binary(200, "", {"content-type": "application/octet-stream"})
    dl.body = _zip(GED)
    http.responses = [FakeResponse(200, NOT_FOUND), FakeResponse(200, NOT_FOUND), FakeResponse(200, READY),
                      FakeResponse(200, REQUEST_DL), dl]
    out = await api.export_gedcom("100", "forest", str(root), task_id="55")
    assert out["status"] == "ready" and out["indi"] == 2


async def test_export_gedcom_not_found_after_grace_raises(api: GeniAPI, http: FakeHTTP, root: Path,
                                                          monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(api_mod, "GEDCOM_NOT_FOUND_GRACE_SECONDS", 0)
    http.responses = [FakeResponse(200, NOT_FOUND)]
    with pytest.raises(ToolError, match="neither ready nor in progress: Your GEDCOM file is not found"):
        await api.export_gedcom("100", "forest", str(root), task_id="55")


async def test_export_gedcom_refuses_linked_output_file(api: GeniAPI, http: FakeHTTP, root: Path,
                                                        tmp_path_factory) -> None:
    target = tmp_path_factory.mktemp("outside") / "victim.txt"
    target.write_text("keep me")
    try:
        os.symlink(target, root / "geni-100-forest-55.ged")
    except OSError:
        pytest.skip("symlinks need privileges on this Windows setup")
    dl = Binary(200, "", {"content-type": "application/octet-stream"})
    dl.body = _zip(GED)
    http.responses = [FakeResponse(200, READY), FakeResponse(200, REQUEST_DL), dl]
    with pytest.raises(ToolError, match="is a link"):
        await api.export_gedcom("100", "forest", str(root), task_id="55")
    assert target.read_text() == "keep me"


async def test_export_gedcom_replaces_existing_file(api: GeniAPI, http: FakeHTTP, root: Path) -> None:
    (root / "geni-100-forest-55.ged").write_bytes(b"old")
    dl = Binary(200, "", {"content-type": "application/octet-stream"})
    dl.body = _zip(GED)
    http.responses = [FakeResponse(200, READY), FakeResponse(200, REQUEST_DL), dl]
    out = await api.export_gedcom("100", "forest", str(root), task_id="55")
    assert Path(out["path"]).read_bytes() == GED
    assert [p.name for p in root.iterdir() if p.name.startswith(".geni-")] == []  # no temp file left behind
