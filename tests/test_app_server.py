"""App runtime server (app_studio/runtime/server.py): workflow rules found by the harness on an IT ticket tracker and
a CRM. A stamp column fills when the status enters its values and clears on reopen (audited, undoable); an "after"
column may not be earlier than its partner; text keys number themselves, also under two creates at once; a missing
link names the record; a port another server holds is reported and the next one used.

The app is the site-visits tracker from test_app_studio (VISITS_SPEC on examples/inputs/site-visits.csv) with a few
columns and tables added here. All data is fictional: made-up sites, engineers, notes and invoice numbers."""
from __future__ import annotations

import copy
import json
import os
import socket
import threading

from app_studio import stack
from app_studio.runtime import server
from test_app_studio import VISITS_SPEC, _sets

DONE = {"when": "status", "in": ["Done"]}


def build(tmp_path):
    s = copy.deepcopy(VISITS_SPEC)
    cols = s["tables"]["visits"]["columns"]
    cols["closed_on"] = {"type": "date", "label": "Closed", "stamp": DONE, "after": "visit_date"}
    cols["closed_at"] = {"type": "datetime", "label": "Closed at", "stamp": DONE, "after": "visit_date"}
    cols["closed_month"] = {"type": "month", "label": "Closed month", "stamp": DONE}
    cols["follow_up"] = {"type": "date", "label": "Follow-up", "after": "visit_date"}
    # Fictional notes, invoice numbers and site names.
    s["tables"]["notes"] = {"label": "Notes", "edit": True, "columns": {
        "visit": {"type": "text", "label": "Visit", "ref": "visits", "required": True}, "note": {"type": "text", "label": "Note"}}}
    s["tables"]["invoices"] = {"label": "Invoices", "key": "inv", "edit": True,
                               "columns": {"inv": {"type": "text", "label": "Invoice"}, "amount": {"type": "money", "label": "Amount"}},
                               "seed": [{"inv": "INV0006", "amount": 10}, {"inv": "INV0007", "amount": 12}]}
    s["tables"]["sites"] = {"label": "Sites", "key": "name", "edit": True, "columns": {"name": {"type": "text", "label": "Name"}},
                            "seed": [{"name": "Hilltop Tower"}, {"name": "Harbour Room"}]}
    folder = tmp_path / "app"
    issues, _rep = stack.assemble(s, _sets(), folder)
    assert not [x for x in issues if x["severity"] == "fail"], issues
    return folder


def call(app, method, path, body=None):
    """Through the same entry the HTTP server uses; no X-User header, so the 'local user' fallback applies."""
    path, _, query = path.partition("?")
    st, _ct, blob = app.handle(method, path, query, json.dumps(body).encode() if body is not None else None)
    return st, json.loads(blob.decode("utf-8"))


NEW = {"site": "Check Point Shed", "status": "Open", "visit_date": "2026-11-02"}


def test_stamp_fills_on_a_board_move_clears_on_reopen_and_undoes(tmp_path):
    app = server.App(build(tmp_path))
    today = server.today()
    st, j = call(app, "POST", "/api/t/visits", NEW)
    assert st == 201, j
    rid = j["row"]["visit_id"]
    assert j["row"]["closed_on"] is None and j["row"]["closed_at"] is None

    st, j = call(app, "PATCH", f"/api/t/visits/{rid}", {"status": "Done"})      # a board move sends the status only
    assert st == 200, j
    row = j["row"]
    assert row["closed_on"] == today and row["closed_at"].startswith(today + "T") and row["closed_month"] == today[:7]
    hist = call(app, "GET", f"/api/t/visits/{rid}")[1]["history"][0]
    assert hist["action"] == "update" and hist["user"] == "local user"
    assert {"status", "closed_on", "closed_at", "closed_month"} <= set(hist["changed"]) and hist["after"]["closed_on"] == today

    st, _ = call(app, "POST", f"/api/undo/{j['audit']}")
    assert st == 200
    back = call(app, "GET", f"/api/t/visits/{rid}")[1]["row"]
    assert back["status"] == "Open" and back["closed_on"] is None and back["closed_month"] is None

    call(app, "PATCH", f"/api/t/visits/{rid}", {"status": "Done", "closed_on": "2026-11-03"})   # a date given is kept
    assert call(app, "PATCH", f"/api/t/visits/{rid}", {"site": "Check Point Shed 2"})[1]["row"]["closed_on"] == "2026-11-03"
    st, j = call(app, "PATCH", f"/api/t/visits/{rid}", {"status": "Open"})                    # reopened: no closed date
    assert st == 200 and j["row"]["closed_on"] is None and j["row"]["closed_at"] is None

    st, j = call(app, "POST", "/api/t/visits", {**NEW, "status": "Done"})
    assert st == 201 and j["row"]["closed_on"] == today
    st, j = call(app, "POST", "/api/t/visits", {**NEW, "closed_on": "2026-11-04"})            # not Done: cleared on create
    assert st == 201 and j["row"]["closed_on"] is None


def test_after_refuses_an_earlier_date(tmp_path):
    app = server.App(build(tmp_path))
    st, j = call(app, "POST", "/api/t/visits", {**NEW, "visit_date": "2026-11-05", "follow_up": "2026-11-02"})
    assert st == 422 and j["field"] == "follow_up", j
    assert j["error"] == "Follow-up (2026-11-02) cannot be before Date (2026-11-05)"
    st, j = call(app, "POST", "/api/t/visits", {**NEW, "visit_date": "2026-11-05", "follow_up": "2026-11-05"})
    assert st == 201, j
    rid = j["row"]["visit_id"]
    assert call(app, "POST", "/api/t/visits", {**NEW, "follow_up": ""})[0] == 201                  # empty passes
    st, j = call(app, "PATCH", f"/api/t/visits/{rid}", {"visit_date": "2026-11-09"})               # moving the other end
    assert st == 422 and j["field"] == "follow_up" and "cannot be before Date (2026-11-09)" in j["error"]

    done = {**NEW, "status": "Done", "visit_date": "2026-11-05"}
    st, j = call(app, "POST", "/api/t/visits", {**done, "closed_on": "2026-11-01"})
    assert st == 422 and j["field"] == "closed_on"
    st, j = call(app, "POST", "/api/t/visits", {**done, "closed_at": "2026-11-05 08:00"})         # same day, finer grain
    assert st == 201 and j["row"]["closed_at"] == "2026-11-05 08:00"
    st, j = call(app, "POST", "/api/t/visits", {**done, "closed_at": "2026-11-04T23:00:00"})
    assert st == 422 and j["field"] == "closed_at"


def test_text_keys_number_themselves(tmp_path):
    app = server.App(build(tmp_path))
    tables = call(app, "GET", "/api/spec")[1]["tables"]
    assert tables["visits"]["auto_key"] == "V-109" and tables["invoices"]["auto_key"] == "INV0008"
    assert "auto_key" not in tables["sites"] and "auto_key" not in tables["notes"]
    assert call(app, "POST", "/api/t/visits", NEW)[1]["row"]["visit_id"] == "V-109"
    assert call(app, "POST", "/api/t/visits", {**NEW, "visit_id": ""})[1]["row"]["visit_id"] == "V-110"
    assert call(app, "POST", "/api/t/visits", {**NEW, "visit_id": "V-200"})[1]["row"]["visit_id"] == "V-200"
    assert call(app, "POST", "/api/t/visits", NEW)[1]["row"]["visit_id"] == "V-201"
    st, j = call(app, "POST", "/api/t/invoices", {"amount": 5})
    assert st == 201 and j["row"]["inv"] == "INV0008"                                             # zero padding kept
    st, j = call(app, "POST", "/api/t/sites", {})                                                  # names follow no pattern
    assert st == 422 and j["error"] == "required: Name"
    call(app, "POST", "/api/t/invoices", {"inv": "OLD-A", "amount": 1})                            # 3 of 4 keys follow INV
    st, j = call(app, "POST", "/api/t/invoices", {"amount": 5})
    assert st == 422 and j["error"] == "required: Invoice"


def test_two_creates_at_once_never_share_a_key(tmp_path):
    folder = build(tmp_path)
    apps = [server.App(folder), server.App(folder)]       # two servers on one app.db: separate locks, one database
    gate = threading.Barrier(8)
    results = []

    def make(app):
        gate.wait()
        results.append(call(app, "POST", "/api/t/visits", NEW))

    threads = [threading.Thread(target=make, args=(apps[i % 2],)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(60)
    assert [st for st, _ in results] == [201] * 8, results
    assert sorted(j["row"]["visit_id"] for _, j in results) == [f"V-{n}" for n in range(109, 117)]


def test_a_missing_link_names_the_record(tmp_path):
    app = server.App(build(tmp_path))
    st, j = call(app, "POST", "/api/t/notes", {"visit": "V-999", "note": "Gate code changed"})
    assert st == 422 and j["field"] == "visit"
    assert j["error"] == "Visit: 'V-999' is not in Visits yet; add it there first"
    assert call(app, "POST", "/api/t/notes", {"visit": "V-101", "note": "Gate code changed"})[0] == 201


def test_the_studio_roundtrip_still_passes(tmp_path):
    """Create, read, edit, undo, delete and undo on every editable table, as the studio checks an app before it ships."""
    assert stack.roundtrip(build(tmp_path)) == []


def test_a_taken_port_is_reported_and_the_next_one_used(tmp_path, capsys, monkeypatch):
    folder = build(tmp_path)
    assert server.AppServer.allow_reuse_address is (os.name != "nt")
    blocker = socket.socket()                           # another program listening, as an older app server did
    blocker.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    blocker.bind(("127.0.0.1", 0))
    blocker.listen(1)
    port = blocker.getsockname()[1]
    first = second = None
    try:
        with monkeypatch.context() as m:                # the bind alone must refuse, without the connect probe
            m.setattr(server, "_answered", lambda host, p: False)
            first = server.serve(folder, port, open_browser=False)
        used = first.server_address[1]
        assert used != port
        out = capsys.readouterr().out.splitlines()
        assert out[0] == f"Port {port} is taken by another program, so this app uses port {used}."
        assert out[1].startswith("Site visits is running at ") and f"http://127.0.0.1:{used}/" in out[1]
        second = server.serve(folder, used, open_browser=False, quiet=True)     # a second app on the first app's port
        assert second.server_address[1] not in (port, used)
        assert capsys.readouterr().out == ""
    finally:
        for h in (first, second):
            if h:
                h.server_close()
        blocker.close()


def test_a_missing_script_is_404_not_the_html_page(tmp_path):
    """A missing script must 404. Serving index.html in its place makes Chrome refuse the MIME type."""
    import urllib.error
    import urllib.request
    folder = build(tmp_path)
    httpd = server.serve(folder, 8871, open_browser=False, quiet=True)
    th = threading.Thread(target=httpd.serve_forever, daemon=True)
    th.start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    try:
        with urllib.request.urlopen(base + "/space.js", timeout=3) as r:
            body = r.read()
            assert r.status == 200 and b"window.Space" in body and b"<!doctype" not in body.lower()
        try:
            urllib.request.urlopen(base + "/missing.js", timeout=3)
            raise AssertionError("a missing script must be 404")
        except urllib.error.HTTPError as e:
            assert e.code == 404
        with urllib.request.urlopen(base + "/s/orders", timeout=3) as r:
            assert r.status == 200 and b"<!doctype" in r.read().lower()
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_the_walk_allows_localhost_and_127_0_0_1_as_the_same_app():
    base = "http://127.0.0.1:8891/"
    assert stack.own_request(base + "app.js", base)
    assert stack.own_request("http://localhost:8891/api/spec", base)
    assert stack.own_request("data:text/plain,x", base)
    assert not stack.own_request("https://tracker.example.com/p.gif", base)
    assert not stack.own_request("http://localhost:8892/api/spec", base)


def test_today_is_the_office_day_not_greenwich(tmp_path, monkeypatch):
    """At 00:30 in Singapore it is still yesterday in UTC: the pages and the rows must agree on the day."""
    import datetime as dt
    import time
    app = server.App(build(tmp_path))
    try:
        for zone, hours in (("XXX-14", 14), ("XXX+12", -12)):          # one of the two is always on another day than UTC
            monkeypatch.setenv("TZ", zone)
            time.tzset()
            here = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=hours)).date()
            row = app.run_sql("SELECT date('now') AS d, date( 'now', '-1 day') AS y, strftime('%Y-%m', 'now') AS m, date('now', 'localtime') AS l, 'now' AS t")["rows"][0]
            assert row == {"d": str(here), "y": str(here - dt.timedelta(days=1)), "m": str(here)[:7], "l": str(here), "t": "now"}
    finally:
        monkeypatch.delenv("TZ", raising=False)
        time.tzset()
