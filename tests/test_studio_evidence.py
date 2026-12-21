"""Evidence: passages, search, the research tools, the citation check, and the agentic model loop.
All data is fictional (example data, not real)."""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from deck_engine.studio import build, evidence as ev, model

BRIEF = """# Proposal brief: claims desk automation (example data, fictional)

## Problem
Claims volume grew 26% since June while headcount stayed at 12 clerks. Handling time rose from 6.8 to 7.6 minutes.

## Options
- Hire 5 more clerks: RM 21,000 a month.
- Automate: RM 147,000 one-off and RM 9,900 a month; payback in about 7 months.
"""
REPORT = "[page 1]\nThe pilot read 3 document types.\n\n[page 2]\nStaff said \"the queue finally moves\" after week 2.\n"
ZH = "# 导师评价（示例数据，虚构）\n\n巡检脚本上线后，单站人工巡检从90分钟降到35分钟。\n\n参与3次割接，零事故。"


def ledger():
    return ev.Ledger.from_texts([("brief.md", "n1", BRIEF), ("pilot.pdf", "n2", REPORT), ("导师评价.md", "n3", ZH)])


def test_passages_keep_file_page_and_heading_and_never_cross_them():
    led = ledger()
    ids = [p["id"] for p in led.passages]
    assert ids == [f"E{i}" for i in range(1, len(ids) + 1)]
    pages = [(p["file"], p["page"]) for p in led.passages if p["file"] == "pilot.pdf"]
    assert pages == [("pilot.pdf", 1), ("pilot.pdf", 2)]
    heads = {p["head"] for p in led.passages if p["file"] == "brief.md"}
    assert any(h.endswith("Problem") for h in heads) and any(h.endswith("Options") for h in heads)
    assert "p.2" in led.where(led.passages[[p["file"] for p in led.passages].index("pilot.pdf") + 1])


def test_long_paragraph_is_cut_at_sentence_ends():
    text = " ".join(f"Sentence {i} says something about the claims desk." for i in range(60))
    ps = ev.split(text, "long.txt")
    assert len(ps) > 1 and all(len(p["text"]) <= ev.CHUNK * 1.5 for p in ps)
    assert all(p["text"].endswith(".") for p in ps)


def test_search_finds_english_and_chinese_and_prefers_the_exact_phrase():
    led = ledger()
    assert led.search("payback months", 1)[0][1]["file"] == "brief.md"
    assert led.search("巡检 节省", 1)[0][1]["file"] == "导师评价.md"
    hit = led.search("the queue finally moves", 1)[0][1]
    assert hit["file"] == "pilot.pdf" and hit["page"] == 2
    assert led.search("quantum entanglement", 3) == []


def test_prompt_shows_every_passage_when_it_fits_else_a_catalogue():
    led = ledger()
    text, complete = led.for_prompt()
    assert complete and "[E1 | brief.md" in text and "### File `pilot.pdf`" in text
    big = ev.Ledger.from_texts([(f"f{i}.txt", "", "\n\n".join(f"Paragraph {j} of file {i}: " + "words " * 80 for j in range(40)))
                                for i in range(3)])
    text, complete = big.for_prompt(20_000)
    assert not complete and "Catalogue of the files" in text and "search_files" in text and len(text) <= 20_000


def test_catalogue_is_a_table_of_contents_with_passage_ids_and_stays_under_the_cap():
    doc = "# Review (fictional)\n\n" + "\n\n".join(
        f"[page {n + 1}]\n## Depot {d} - month {m}\n\n" + "\n\n".join(f"Note {k} on depot {d}: " + "routine words " * 30 for k in range(6))
        for n, (d, m) in enumerate((d, m) for d in "ABCDEF" for m in range(1, 13)))
    led = ev.Ledger.from_texts([("review.md", "", doc)])
    text, complete = led.for_prompt(30_000)
    assert not complete and len(text) <= 30_000
    assert "- Depot C - month 7 (E" in text and "p.31)" in text
    assert led.where(led.passages[-1]).endswith("Depot F - month 12")


def test_research_tools_search_read_and_query_exactly():
    rows = [{"month": "Jun", "site": "North", "claims": 100}, {"month": "Jun", "site": "South", "claims": 50},
            {"month": "Jul", "site": "North", "claims": 120}]
    r = ev.Research(ledger(), [{"name": "claims", "label": "claims.csv", "rows": rows}])
    assert [t["name"] for t in r.tools()] == ["search_files", "read_passages", "list_quotes", "query_table", "list_icons", "search_photos"]
    out, err = r.run("list_quotes", {})
    pilot2 = next(p["id"] for p in r.ledger.passages if p["page"] == 2)
    assert not err and f'[{pilot2} | pilot.pdf, p.2' in out and '"the queue finally moves"' in out
    assert r.run("list_quotes", {"file": "brief.md"}) == ("(no quotations in `brief.md`)", False)
    r.trace.clear()
    out, err = r.run("search_files", {"queries": ["payback", "割接"], "per_query": 2})
    assert not err and "## payback" in out and "brief.md" in out and "导师评价.md" in out
    out, err = r.run("read_passages", {"ids": ["E1", "E999"]})
    assert not err and "[E1 |" in out and "no such passage: E999" in out
    out, err = r.run("query_table", {"dataset": "claims", "group_by": "site", "agg": {"total": "sum:claims"}, "sort": "-total"})
    assert not err and "North,220" in out and "South,50" in out and "over all 3 rows" in out
    assert r.run("query_table", {"dataset": "nope"})[1] is True
    assert r.run("search_files", {"queries": []})[1] is True
    assert r.run("search_files", "not an object")[1] is True
    assert [t["tool"] for t in r.trace] == ["search_files", "read_passages", "query_table"]
    assert [t["name"] for t in ev.Research(None, []).tools()] == ["list_icons", "search_photos"]
    # a repair round gets what was fetched, so it does not fetch it again
    mem = r.memory()
    assert mem.startswith("## Evidence you already fetched") and "North,220" in mem and "[E1 |" in mem
    assert ev.Research(ledger(), []).memory() == ""


def _deck(slide):
    return {"kind": "deck", "slides": [{"layout": "cover", "title": "Example deck (fictional)"}, slide]}


def test_check_fails_a_made_up_quote_and_asks_for_missing_cites():
    led = ledger()
    pilot2 = next(p["id"] for p in led.passages if p["page"] == 2)
    brief_opts = next(p["id"] for p in led.passages if "147,000" in p["text"])
    made_up = _deck({"layout": "statement", "title": "Staff said \"everything is now perfect\" after the pilot"})
    res = ev.check(made_up, led, {}, "")
    assert [x["rule"] for x in res["slides"][1]["issues"]] == ["misquote"]
    uncited = _deck({"layout": "statement", "title": "Staff said \"the queue finally moves\"; payback in about 7 months, RM 147,000 one-off"})
    rules = [x["msg"] for x in ev.check(uncited, led, {}, "")["slides"][1]["issues"]]
    assert any(pilot2 in m and "quote" in m for m in rules) and any("147,000" in m and brief_opts in m for m in rules)
    cited = _deck({"layout": "statement", "cite": [pilot2, brief_opts],
                   "title": "Staff said \"the queue finally moves\"; payback in about 7 months, RM 147,000 one-off"})
    res = ev.check(cited, led, {}, "")
    assert res["slides"][1]["issues"] == [] and res["slides"][1]["cites"] == [pilot2, brief_opts]
    bad = _deck({"layout": "statement", "title": "A plain claim", "cite": ["E77", "page 3"]})
    assert [x["rule"] for x in ev.check(bad, led, {}, "")["slides"][1]["issues"]] == ["cite", "cite"]


def test_check_leaves_figures_the_data_or_the_brief_holds_alone():
    led = ledger()
    deck = _deck({"layout": "statement", "title": "Volume 18,329 in June; we ask for RM 147,000"})
    res = ev.check(deck, led, {"claims": [{"month": "Jun", "claims": 18329}]}, "Approve RM 147,000 (example data)")
    assert res["slides"][1]["issues"] == []


def test_a_long_passage_shows_the_stretch_the_slide_rests_on():
    filler = " ".join(f"The team reviewed routine item {k} this month and logged it." for k in range(30))
    led = ev.Ledger.from_texts([("review.md", "", "## Heron - May (fictional)\n\n" + filler
                                 + " Customer panel: \"the engineer arrived with the right part\".")])
    pid = led.passages[-1]["id"]
    slide = {"layout": "statement", "title": "\"the engineer arrived with the right part\"", "cite": [pid]}
    res = ev.check(_deck(slide), led, {}, "")
    assert "the engineer arrived" in res["slides"][1]["focus"][pid]
    spec = _deck(dict(slide))
    ev.speaker_notes(spec, led)
    assert "the engineer arrived" in spec["slides"][1]["notes"]


def test_a_sentence_whose_figures_all_trace_counts_as_grounded():
    led = ledger()
    rows = {"plan": [{"month": "10月", "rate": 90}, {"month": "11月", "rate": 73}]}
    traced = ev.check(_deck({"layout": "statement", "title": "六个月里五个月完成率达90%以上，仅11月降到73%"}), led, rows, "")
    assert traced["slides"][1]["grounded"] == 1.0
    made_up = ev.check(_deck({"layout": "statement", "title": "六个月里五个月完成率达97%以上，仅11月降到61%"}), led, rows, "")
    assert made_up["slides"][1]["grounded"] < 1.0


def test_problems_names_cited_files_and_puts_the_evidence_in_speaker_notes():
    led = ledger()
    pid = next(p["id"] for p in led.passages if "147,000" in p["text"])
    spec = {"kind": "deck", "meta": {"title": "Example (fictional)", "lang": "en"}, "style": {"pack": "consult"},
            "slides": [{"layout": "cover", "title": "Automate the claims desk (example data)"},
                       {"layout": "statement", "title": "Automation costs RM 147,000 one-off and pays back in about 7 months",
                        "cite": [pid]}]}
    opts = {"brief": "Claims desk proposal (example data)", "notes_read": [{"name": n, "text": t} for n, _, t in
                                                                          [("brief.md", "", BRIEF), ("pilot.pdf", "", REPORT), ("导师评价.md", "", ZH)]]}
    res = build.problems(spec, opts, [])
    assert res["stage"] == "checked"
    s = res["bound"]["slides"][1]
    assert "brief.md" in s["source"] and s["notes"].startswith("Evidence:") and pid in s["notes"]
    e = res["report"]["evidence"]
    assert pid in e["passages"] and e["slides"][1]["cites"] == [pid] and e["passages"][pid]["file"] == "brief.md"


# ---------------------------------------------------------------- the model loop, against a local stub

def _reply(content=None, calls=None):
    """One OpenAI-shaped chat completion, as OpenVault or the Cursor API returns it."""
    msg = {"role": "assistant", "content": content}
    if calls:
        msg["tool_calls"] = [{"id": c["id"], "type": "function",
                              "function": {"name": c["name"], "arguments": json.dumps(c["input"], ensure_ascii=False)}}
                             for c in calls]
    return json.dumps({"choices": [{"message": msg, "finish_reason": "tool_calls" if calls else "stop"}],
                       "usage": {"prompt_tokens": 10, "completion_tokens": 5,
                                 "prompt_tokens_details": {"cached_tokens": 4}}}).encode()


def test_model_fetches_evidence_in_batches_then_answers(monkeypatch):
    seen = []
    replies = [_reply(calls=[{"id": "call_1", "name": "search_files", "input": {"queries": ["payback", "割接"]}},
                             {"id": "call_2", "name": "read_passages", "input": {"ids": ["E1"]}}]),
               _reply('{"title": "ok"}')]

    class Stub(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["content-length"])))
            seen.append(body)
            data = replies[min(len(seen), len(replies)) - 1]
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    srv = HTTPServer(("127.0.0.1", 0), Stub)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    research = ev.Research(ledger(), [])
    started = []
    try:
        monkeypatch.delenv("DECK_STUDIO_CURSOR", raising=False)
        monkeypatch.setenv("OPENVAULT_KEY", "test-not-a-real-key")
        monkeypatch.setenv("OPENVAULT_URL", f"http://127.0.0.1:{srv.server_port}")
        text, usage = model.ask("SYSTEM", "USER", model="reason", tools=research.tools(), run_tool=research.run,
                                on_tool=lambda n, i: started.append(n))
    finally:
        srv.shutdown()
    assert model.json_from(text) == {"title": "ok"}
    assert started == ["search_files", "read_passages"] and usage["tool_turns"] == 1
    assert usage["input_tokens"] == 20 and usage["cache_read_tokens"] == 8
    first, second = seen
    assert [t["function"]["name"] for t in first["tools"]] == ["search_files", "read_passages", "list_quotes", "list_icons", "search_photos"]
    assert first["role"] == "reason" and "model" not in first   # a role name, never a model name
    assert second["messages"][2]["role"] == "assistant" and second["messages"][2]["tool_calls"][0]["id"] == "call_1"
    results = [m for m in second["messages"] if m["role"] == "tool"]
    assert [r["tool_call_id"] for r in results] == ["call_1", "call_2"]
    assert "brief.md" in results[0]["content"] and "[E1 |" in results[1]["content"]


def test_tool_rounds_stop_at_the_budget(monkeypatch):
    seen = []
    loop = _reply(calls=[{"id": "call_x", "name": "search_files", "input": {"queries": ["payback"]}}])

    class Stub(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            seen.append(json.loads(self.rfile.read(int(self.headers["content-length"]))))
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(loop)))
            self.end_headers()
            self.wfile.write(loop)

    srv = HTTPServer(("127.0.0.1", 0), Stub)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    research = ev.Research(ledger(), [])
    try:
        monkeypatch.delenv("DECK_STUDIO_CURSOR", raising=False)
        monkeypatch.setenv("OPENVAULT_KEY", "test-not-a-real-key")
        monkeypatch.setenv("OPENVAULT_URL", f"http://127.0.0.1:{srv.server_port}")
        with pytest.raises(model.ModelError, match="never wrote the answer"):
            model.ask("SYSTEM", "USER", tools=research.tools(), run_tool=research.run, max_turns=2)
    finally:
        srv.shutdown()
    assert len(seen) == 4   # two tool rounds, one past the budget, then it gives up
    last = seen[-1]["messages"]
    assert any(m["role"] == "user" and "last tool round" in m["content"] for m in last)
    assert any(m["role"] == "tool" and m["content"].startswith("Error: Tool budget used up") for m in last)
