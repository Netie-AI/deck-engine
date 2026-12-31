"""A key and an address in, a working setup out: models found per key, sorted by what they are, tested, routed."""
import base64
import io
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from deck_engine.studio import autoconnect, connections, model, provider

# what each key of the invented plaza lists; the video model is the one nobody may call by accident
LISTS = {"k-max": ["deepseek-v4.1-flash", "glm-5.3", "qwen3.8-27b", "minimax-h3", "platform-tts", "qwen-image-2.1", "qwen3-embedding-8b"],
         "k-free": ["deepseek-v4.1-flash", "qwen4-35b-a3b"]}


class Plaza(BaseHTTPRequestHandler):
    calls: list = []
    down: set = set()
    spent: set = set()          # keys at their limit
    refused: set = set()

    def log_message(self, *a):
        pass

    def _send(self, code, body):
        b = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    @property
    def key(self):
        return (self.headers.get("Authorization") or "")[7:]

    def do_GET(self):
        if self.path == "/api/pricing":
            return self._send(200, {"data": [{"model_name": "qwen-image-2.1", "quota_type": 1}]})
        if self.key not in LISTS or self.key in self.refused:
            return self._send(401, {"error": "no"})
        self._send(200, {"data": [{"id": i, "supported_endpoint_types": ["openai"]} for i in LISTS[self.key]]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        m, c = body["model"], body["messages"][-1]["content"]
        self.calls.append((self.key, m))
        if self.key in self.refused:
            return self._send(401, {"error": {"message": "bad key"}})
        if m not in LISTS.get(self.key, []) or m in self.down:
            return self._send(503, {"error": {"message": "no available channel"}})
        if self.key in self.spent:
            return self._send(429, {"error": {"message": "limit"}})
        said = "ok"
        if isinstance(c, list):
            said = "a picture of something"
            if m == "qwen3.8-27b":          # the only one that can really see: it is given the true number
                said = f"The number is {Plaza.number}."
        self._send(200, {"choices": [{"message": {"content": said}}]})


@pytest.fixture()
def plaza(monkeypatch, tmp_path):
    for n in connections.SET_BY_PAGE + ("ASCEND_API_MAX", "ASCEND_API_DEF", "ASCEND_API_FREE", "ASCEND_API_KEY", "OPENVAULT_KEY", "OPENVAULT_URL", "DECK_STUDIO_CURSOR"):
        monkeypatch.setenv(n, "x")
        monkeypatch.delenv(n)
    Plaza.calls, Plaza.down, Plaza.spent, Plaza.refused = [], set(), set(), set()
    real = autoconnect._number_picture

    def pic():
        n, url = real()
        Plaza.number = n
        return n, url
    monkeypatch.setattr(autoconnect, "_number_picture", pic)
    monkeypatch.setattr(model, "ENV_FILE", tmp_path / ".env")
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Plaza)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setenv("ASCEND_API_MAX", "k-max")
    monkeypatch.setenv("ASCEND_API_FREE", "k-free")
    yield tmp_path, f"http://127.0.0.1:{srv.server_address[1]}/v1"
    srv.shutdown()


def say():
    return provider.complete("reason", [{"role": "user", "content": "hi"}], max_tokens=50)


def test_key_and_address_are_enough(plaza):
    store, base = plaza
    r = autoconnect.discover(store, "ascend", base)
    assert r["ok"] and r["model"] == "deepseek-v4.1-flash" and r["vision"] == "qwen3.8-27b" and r["routes"]["strong"] == "glm-5.3"
    by = {m["id"]: m for m in r["models"]}
    assert by["deepseek-v4.1-flash"]["keys"] == ["free", "max"] and by["qwen4-35b-a3b"]["keys"] == ["free"]
    assert {i: by[i]["type"] for i in ("minimax-h3", "platform-tts", "qwen-image-2.1", "qwen3-embedding-8b")} == {
        "minimax-h3": "video", "platform-tts": "speech", "qwen-image-2.1": "image", "qwen3-embedding-8b": "embedding"}
    assert not {m for _k, m in Plaza.calls} & {"minimax-h3", "platform-tts", "qwen-image-2.1", "qwen3-embedding-8b"}     # paid per task: never called
    text = (store / "providers.json").read_text()
    assert "k-max" not in text + json.dumps(r) and "k-free" not in text + json.dumps(r)
    assert say()[1]["model"] == "deepseek-v4.1-flash"


def test_a_key_at_its_limit_or_refused_is_followed_by_the_next(plaza):
    store, base = plaza
    autoconnect.discover(store, "ascend", base)
    for trouble in ("spent", "refused"):
        Plaza.calls, Plaza.spent, Plaza.refused = [], set(), set()
        setattr(Plaza, trouble, {"k-free"})
        text, usage = say()
        assert text == "ok" and usage["model"] == "deepseek-v4.1-flash" and Plaza.calls[-1] == ("k-max", "deepseek-v4.1-flash")
    Plaza.calls, Plaza.refused = [], set()
    say()
    assert [k for k, _ in Plaza.calls] == ["k-free"]             # max is not spent while a cheaper key works


def test_when_every_key_is_refused_it_says_so_and_stops(plaza):
    store, base = plaza
    autoconnect.discover(store, "ascend", base)
    Plaza.calls, Plaza.refused = [], {"k-max", "k-free"}
    with pytest.raises(provider.ProviderError) as e:
        say()
    assert e.value.status == 401 and len(Plaza.calls) == 2          # each key once, no storm


def test_a_model_on_the_other_key_steps_in(plaza):
    store, base = plaza
    autoconnect.discover(store, "ascend", base)
    Plaza.down = {"deepseek-v4.1-flash", "glm-5.3"}
    _, usage = say()
    assert usage["model"] == "qwen4-35b-a3b" and usage["fallback_from"]


def test_a_dead_model_gets_no_job_and_a_gone_one_is_replaced(plaza, monkeypatch):
    store, base = plaza
    Plaza.down = {"deepseek-v4.1-flash"}
    r = autoconnect.discover(store, "ascend", base)
    assert r["model"] == "qwen4-35b-a3b" and "deepseek-v4.1-flash" not in r["fallback"]         # not glm-5.3: only the max key opens it
    Plaza.down = {"deepseek-v4.1-flash", "qwen4-35b-a3b"}
    assert autoconnect.discover(store, "ascend", base)["model"] == "glm-5.3"                      # no cheaper one answers
    Plaza.down = set()
    monkeypatch.setitem(LISTS, "k-max", ["qwen3.8-27b"])
    monkeypatch.setitem(LISTS, "k-free", ["qwen4-35b-a3b"])
    r = autoconnect.discover(store, "ascend", base)
    assert r["model"] == "qwen4-35b-a3b" and r["changed"] == ["glm-5.3 is gone, now qwen4-35b-a3b"]


def test_a_choice_by_hand_stays(plaza):
    store, base = plaza
    autoconnect.discover(store, "ascend", base)
    p = next(x for x in connections.load(store)["providers"] if x["kind"] == "ascend")
    connections.save(store, "ascend", [dict(p, model="qwen3.8-27b", fallback=[])])
    assert autoconnect.discover(store, "ascend", base)["model"] == "qwen3.8-27b"
    Plaza.down = {"qwen3.8-27b"}                                  # not answering today is no reason to forget the choice
    assert autoconnect.discover(store, "ascend", base)["model"] == "qwen3.8-27b"


def test_off_the_network_the_last_setup_stays(plaza):
    store, base = plaza
    autoconnect.discover(store, "ascend", base)
    before = (store / "providers.json").read_text()
    r = autoconnect.discover(store, "ascend", "http://127.0.0.1:9/v1")
    assert not r["ok"] and "VPN" in r["error"] and (store / "providers.json").read_text() == before


def test_the_number_is_really_in_the_picture():
    from PIL import Image
    _n, url = autoconnect._number_picture()
    im = Image.open(io.BytesIO(base64.b64decode(url.split(",")[1]))).convert("L")
    assert sum(im.histogram()[:100]) > 800
