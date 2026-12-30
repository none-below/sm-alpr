"""Tests for scripts/muckrock_snapshot.py: parsing, Cloudflare email decoding,
redaction, and change detection, on a synthetic request page (no network)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))
import muckrock_snapshot as ms  # noqa: E402


def cfemail(addr: str, key: int = 0x5A) -> str:
    return f"{key:02x}" + "".join(f"{ord(c) ^ key:02x}" for c in addr)


def comm(cid, sender, when, subject, channel, body, files=""):
    return f"""
<section class=" collapsable communication textbox  " id="comm-{cid}">
  <header class="textbox__header communication-header">
    <p class="from">From: {sender}</p>
    <div class="actionables nocollapse"><a href="#comm-{cid}" class="permalink">
      <time datetime="{when}" class="date">x</time></a></div>
  </header>
  <section class="textbox__section communication-metadata">
    <p class="small subject">Subject: {subject}</p>
    <span><span class="small badge">
      {channel}
    </span></span>
  </section>
  <section class="textbox__section communication-body">{body}</section>
  {files}
</section>"""


AGENCY_FILE = """<ul class="files"><li>
<div class="file" data-title="Response Letter.pdf"><div class="file-info">
<a href="https://cdn.muckrock.com/foia_files/2026/10/08/Response_Letter.pdf" class="action">Download</a>
</div></div></li></ul>"""

PAGE = f"""<html><body>
<h1 class="state">Test request title</h1>
<a href="/agency/some-city-1/some-police-department-2/">Some Police Department</a>
<table class="numbers"><tr class="tracking-number"><td>Tracking #</td><td><p>P000001-010126</p></td></tr></table>
<table class="dates">
  <tr class="submitted"><td class="label">Submitted</td><td class="date">Sept. 25, 2026</td></tr>
  <tr class="due"><td class="label">Due</td><td class="date failure">Oct. 5, 2026</td></tr>
  <tr class="estimated-completion"><td class="label">Est. Completion</td><td class="date"> None </td></tr>
</table>
<section class="status manager" id="request-status">Status <span>Awaiting Response</span></section>
<div class="communications-list">
{comm(1, "Pat Requesterson", "2026-09-25T10:00:00-04:00", "CPRA request", "Portal",
      "<p>To Whom It May Concern:</p><p>Please send records.<br>Sincerely,<br>Pat Requesterson</p>")}
{comm(2, "Some Police Department", "2026-10-07T17:00:00-04:00", "RE: CPRA request", "Email",
      "<p>Dear Pat Requesterson:</p><p>Mr. Requesterson, contact "
      f'<a href="/cdn-cgi/l/email-protection" class="__cf_email__" data-cfemail="{cfemail("records@city.gov")}">[email&#160;protected]</a>'
      ".<br>Upload documents directly: https://u1.ct.sendgrid.net/ls/click?upn=SECRET<br>"
      "Reply to 99999-12345678@requests.muckrock.com</p>",
      files=AGENCY_FILE)}
</div>
<section role="tabpanel" class="tab-panel files" id="files">
  <div class="file" data-title="should-not-be-a-communication.pdf"></div>
</section>
</body></html>"""

URL = "https://www.muckrock.com/foi/some-city-1/test-request-123456/#"


def parsed():
    return ms.redact(ms.parse_request(PAGE, URL))


def test_request_fields():
    r = parsed()
    assert r["muckrock_id"] == 123456
    assert r["url"] == "https://www.muckrock.com/foi/some-city-1/test-request-123456/"
    assert r["title"] == "Test request title"
    assert r["agency"] == "Some Police Department"
    assert r["agency_tracking_number"] == "P000001-010126"
    assert r["status"] == "Awaiting Response"


def test_dates_and_overdue_flag():
    r = parsed()
    assert r["dates"] == {
        "submitted": "Sept. 25, 2026",
        "due": "Oct. 5, 2026",
        "estimated-completion": "None",
    }
    assert r["overdue"] == ["due"]


def test_communications_and_attachments():
    c = parsed()["communications"]
    assert [x["id"] for x in c] == ["comm-1", "comm-2"]
    assert c[1]["from"] == "Some Police Department"
    assert c[1]["channel"] == "Email"
    assert c[1]["datetime"] == "2026-10-07T17:00:00-04:00"
    assert c[1]["attachments"] == [{
        "title": "Response Letter.pdf",
        "url": "https://cdn.muckrock.com/foia_files/2026/10/08/Response_Letter.pdf",
    }]


def test_cloudflare_email_decoded():
    assert "records@city.gov" in parsed()["communications"][1]["body"]


def test_redactions():
    r = parsed()
    text = ms.thread_text(r)
    assert "Requesterson" not in text
    assert r["communications"][0]["from"] == "Pat"
    assert "Dear Pat:" in r["communications"][1]["body"]
    assert "Mr. [surname redacted]" in r["communications"][1]["body"]
    assert "SECRET" not in text and "sendgrid" not in text
    assert "[MuckRock upload link removed]" in text
    assert "requests.muckrock.com" not in text
    assert "[MuckRock request address]" in text


def test_surname_re_misspellings_and_filenames():
    rx = ms.surname_re("Requesterson")
    for hit in ("Requesterson", "REQUESTERSON", "Requestarson", "Requestrson", "Requessterson", "Requetserson",
                "Requestersons", "26-1_PRAR_Pat_Requesterson_P01.pdf", "Pat_Requestarson_P01.pdf"):
        assert rx.search(hit), hit
    for miss in ("requester", "Requesting", "Peterson", "Requastarson", "xRequestersonville"):
        assert not rx.search(miss), miss
    # Too short to allow misspellings: "Lee" must not take out "Let" or "See".
    assert ms.surname_re("Lee").search("Pat Lee") and not ms.surname_re("Lee").search("Let me see")


def test_misspelled_surname_redacted_in_attachment_name():
    raw = {**API_RAW, "files": {"500": {
        "title": "26-1_PRAR_Pat_Requestarson_P01", "ffile": "https://cdn.muckrock.com/26-1_PRAR_Pat_Requestarson_P01.pdf"}}}
    text = ms.thread_text(ms.redact(ms.parse_api(raw, URL, ms.date.fromisoformat("2026-10-09"))))
    assert "Requestarson" not in text and "PRAR_Pat_[surname redacted]_P01" in text


def test_thread_hash_stable():
    assert ms.thread_text(parsed()) == ms.thread_text(parsed())


# api_v2 path: the same request dict, built from the API's JSON.

def api_comm(cid, from_user, when, body, response=False, files=()):
    return {"id": cid, "from_user": from_user, "datetime": when, "subject": "RE: CPRA request",
            "communication": body, "response": response, "autogenerated": False, "files": list(files)}


API_RAW = {
    "request": {
        "id": 123456, "title": "Test request title", "status": "processed", "user": 7, "agency": 9,
        "tracking_id": "", "datetime_submitted": "2026-09-25T10:00:00-04:00", "date_due": "2026-10-05",
        "datetime_done": None, "embargo_status": "public",
    },
    "communications": [
        api_comm(1, 7, "2026-09-25T10:00:00-04:00", "Please send records.\r\nSincerely,\r\nPat Requesterson"),
        api_comm(2, 42, "2026-10-01T01:00:00-04:00", "Following up.\r\n\r\n\r\n\r\nThanks"),
        api_comm(3, 55, "2026-10-07T17:00:00-04:00",
                 "Dear Pat Requesterson:\r\nUpload documents directly: https://www.muckrock.com/respond/3/"
                 "\r\nJen [cid:image001.jpg@01DD5FA1.FFCECFE0] Records Unit",
                 response=True, files=[500]),
    ],
    "files": {"500": {"title": "Response Letter",
                      "ffile": "https://cdn.muckrock.com/foia_files/2026/10/07/Response_Letter.pdf"}},
    "requester": "Pat Requesterson",
    "agency": "Some Police Department",
}


def api_parsed(today="2026-10-09"):
    return ms.redact(ms.parse_api(API_RAW, URL, ms.date.fromisoformat(today)))


def test_api_request_fields():
    r = api_parsed()
    assert r["muckrock_id"] == 123456
    assert r["url"] == "https://www.muckrock.com/foi/some-city-1/test-request-123456/"
    assert r["agency"] == "Some Police Department"
    assert r["agency_tracking_number"] is None
    assert r["status"] == "Awaiting Response"
    assert r["dates"] == {"submitted": "2026-09-25", "due": "2026-10-05"}


def test_api_overdue_only_while_awaiting_and_past_due():
    assert api_parsed("2026-10-09")["overdue"] == ["due"]
    assert api_parsed("2026-10-05")["overdue"] == []


def test_api_senders_bodies_and_attachments():
    c = api_parsed()["communications"]
    assert [x["from"] for x in c] == ["Pat", "Muckrock Staff", "Some Police Department"]
    assert c[1]["body"] == "Following up.\n\nThanks"
    assert c[2]["attachments"] == [{
        "title": "Response Letter",
        "url": "https://cdn.muckrock.com/foia_files/2026/10/07/Response_Letter.pdf",
    }]
    text = ms.thread_text(api_parsed())
    assert "Requesterson" not in text and "\r" not in text
    assert "muckrock.com/respond" not in text
    assert "cid:" not in text and "Jen Records Unit" in c[2]["body"]


def test_bare_respond_link_removed():
    raw = {**API_RAW, "communications": API_RAW["communications"] + [
        api_comm(4, 7, "2026-10-08T10:00:00-04:00",
                 "Thanks\r\nView request history, upload responsive documents, and report problems here:\r\n"
                 "https://www.muckrock.com/respond/2496798/\r\nFiled via MuckRock.com"),
    ]}
    text = ms.thread_text(ms.redact(ms.parse_api(raw, URL, ms.date.fromisoformat("2026-10-09"))))
    assert "muckrock.com/respond" not in text
    assert "[MuckRock upload link removed]" in text


def test_leaking_attachment_held_back(tmp_path, monkeypatch):
    folder, hold = tmp_path / "muckrock-1", tmp_path / "hold"
    folder.mkdir()
    bodies = {"echo.csv": b"Name: Pat Requesterson\nEmail: 1-2@requests.muckrock.com\n", "letter.csv": b"Records attached.\n",
              "PRAR_Pat_Requestarson_P01.csv": b"Records attached.\n"}

    def fake_curl(cmd, check):
        Path(cmd[cmd.index("-o") + 1]).write_bytes(bodies[Path(cmd[-1]).name])

    monkeypatch.setattr(ms.subprocess, "run", fake_curl)
    req = {"communications": [
        {"from": "Pat Requesterson", "attachments": [{"url": "https://cdn.muckrock.com/our-own-exhibit.csv"}]},
        {"from": "Agency", "attachments": [{"url": f"https://cdn.muckrock.com/{n}"} for n in bodies]},
    ]}
    leak = [ms.ROUTING_ADDR_RE, ms.RESPOND_LINK_RE, ms.surname_re("Requesterson")]
    saved = ms.download_attachments(req, folder, "Pat Requesterson", leak, hold)
    assert saved == [folder / "letter.csv"]
    assert not (folder / "echo.csv").exists()
    assert (hold / "muckrock-1__echo.csv").exists()
    assert (hold / "muckrock-1__PRAR_Pat_Requestarson_P01.csv").exists()


def test_oversize_attachment_held_back_and_not_fetched_twice(tmp_path, monkeypatch):
    fetched = []

    def fake_curl(cmd, check):
        dest = Path(cmd[cmd.index("-o") + 1])
        fetched.append(dest.name)
        dest.write_bytes(b"x" * (20 if dest.suffix == ".zip" else 5))

    monkeypatch.setattr(ms.subprocess, "run", fake_curl)
    monkeypatch.setattr(ms, "MAX_REPO_BYTES", 10)
    req = {"communications": [{"from": "Some Police Department", "attachments": [
        {"title": t, "url": f"https://cdn.muckrock.com/{t}"} for t in ("logs.zip", "small.csv")]}]}
    folder = tmp_path / "repo" / "muckrock-1"
    folder.mkdir(parents=True)
    saved = ms.download_attachments(req, folder, "Pat Requesterson", [], tmp_path / "held" / "run-1")
    assert [p.name for p in saved] == ["small.csv"]
    assert [p.name for p in folder.iterdir()] == ["small.csv"]
    assert (tmp_path / "held/run-1/muckrock-1__logs.zip").exists()
    # A later run has its own hold folder, and finds the zip in the earlier one.
    ms.download_attachments(req, folder, "Pat Requesterson", [], tmp_path / "held" / "run-2")
    assert fetched == ["logs.zip", "small.csv"]
