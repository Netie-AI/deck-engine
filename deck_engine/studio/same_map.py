"""How the boxes of a sample page hang together, read from where they stand. No model.

A dense page is not 55 boxes: it is columns with a name, cards in them, and rows that say the same kind of thing about every
column. A model that only sees boxes puts the name of one card over the lines of another; a strong model does it seldom, a light
one on every page. So the page is measured once and the model gets cards and columns:
    kin(slots)      page["map"]: cards [(name, lines)], columns {name: {cards, under}}, rows [(name, ids)]; the room of a box
                    ends where the box inside it starts
    ask(page)       the cards as one question each, and the lines that say what belongs to what
    spread(got)     the answer to a card back in its two boxes, with one set of facts
    odd(...)        a card whose name does not stand in the facts of its lines"""
from __future__ import annotations

import re

LINE = 1.2


def _in(b, t) -> bool:
    x, y = b[0] + b[2] / 2, b[1] + b[3] / 2
    return t[0] <= x <= t[0] + t[2] and t[1] <= y <= t[1] + t[3] and b[3] < t[3] * .86 and b[2] <= t[2] + 3 and b[2] * b[3] < t[2] * t[3] * .8


def kin(slots: list, inset) -> dict | None:
    """inset(slot): points between the top of a box and its first line."""
    texts = [x for x in slots if x.kind == "text"]
    up = {}
    for b in texts:
        over = [t for t in texts if t is not b and _in(b.rect, t.rect)]
        if over:
            up[b.id] = min(over, key=lambda t: t.rect[2] * t.rect[3])
    kids: dict[str, list] = {}
    for b in texts:
        if b.id in up:
            kids.setdefault(up[b.id].id, []).append(b)
    by = {x.id: x for x in texts}
    for i, ks in kids.items():                              # the words of a box end where the box inside it starts
        t, first = by[i], min(k.rect[1] for k in ks)
        room = first - t.rect[1] - inset(t)
        z = t.looks[t.order[0]]["size"]
        if room >= z * .9 and not t.vertical:
            t.room, t.head = max(z * LINE, room), True
            t.cap = max(2, int(min(t.rect[2], t.rect[4]) // z) * max(1, int(t.room // (z * LINE))))
    cards = [(i, ks[0].id) for i, ks in kids.items() if len(ks) == 1 and ks[0].id not in kids and by[i].cap <= 24 and ks[0].rect[1] > by[i].rect[1] + by[i].rect[3] * .15]
    if len(cards) < 3:
        return None
    named, inner = {a for a, _ in cards}, {b for _, b in cards}
    for _, b in cards:                                      # cards side by side have the same room, however few words the sample put in one of them
        t = by[b]
        peers = [by[k] for _, k in cards if abs(by[k].rect[1] - t.rect[1]) < 14 and abs(by[k].rect[2] - t.rect[2]) < t.rect[2] * .35]
        room, z = min(max(k.room for k in peers), t.rect[3] * 1.06), t.looks[t.order[0]]["size"]
        if room > t.room * 1.2:
            t.room, t.cap = room, max(t.cap, int(t.rect[4] // z) * max(1, int(room // (z * LINE * 1.1))))
    cols, full = {}, [by[i].rect for i, ks in kids.items() if sum(k.id in named for k in ks) >= 2]
    for i, ks in kids.items():
        mine, r = [k.id for k in ks if k.id in named], by[i].rect
        if len(mine) >= 2 or mine and any(abs(r[1] - q[1]) < 8 and abs(r[3] - q[3]) < 12 for q in full):      # one card is a column too when it stands in line with the others
            t = by[i]
            under = [x for x in texts if x.id not in named | inner and x.id != i and abs(x.rect[0] - t.rect[0]) < 10 and abs(x.rect[2] - t.rect[2]) < 14 and x.rect[1] >= t.rect[1] + t.rect[3] - 6]
            cols[i] = {"cards": sorted(mine, key=lambda k: by[k].rect[0]), "under": [x.id for x in sorted(under, key=lambda x: x.rect[1])]}
    if len(cols) > 1:                                       # a row runs through the lanes: a box that stands under one of them by chance belongs to another part of the page
        level = lambda k, i: abs(by[k].rect[1] - by[i].rect[1]) < 8      # noqa: E731
        shared = {i for c in cols.values() for i in c["under"] if sum(any(level(k, i) for k in q["under"]) for q in cols.values()) > len(cols) / 2}
        for c in cols.values():
            c["under"] = [i for i in c["under"] if i in shared]
    rows = []
    if cols:
        left = min(by[i].rect[0] for i in cols)
        for x in texts:
            if x.rect[0] + x.rect[2] <= left + 4 and x.id not in kids:
                mine = [i for c in cols.values() for i in c["under"] if x.rect[1] - 4 <= by[i].rect[1] + by[i].rect[3] / 2 <= x.rect[1] + x.rect[3] + 4]
                on = [i for i in cols if x.rect[1] - 4 <= by[i].rect[1] + by[i].rect[3] / 2 <= x.rect[1] + x.rect[3] + 4]
                if (mine or on) and not (mine and on):      # a label over all rows names the page part, not a row
                    rows.append((x.id, mine or ["the cards"]))
    heads = {i: [k.id for k in sorted(ks, key=lambda k: (k.rect[1], k.rect[0]))] for i, ks in kids.items() if i not in cols and i not in named}
    return {"heads": heads, "cards": sorted(cards, key=lambda c: (round(by[c[0]].rect[1] / 20), by[c[0]].rect[0])), "columns": cols, "rows": rows}


def ask(page: dict) -> tuple[set[str], list[dict], str]:
    """(slots that are not asked one by one, the cards, what belongs to what)."""
    m = page.get("map")
    if not m:
        return set(), [], ""
    by = {x.id: x for x in page["slots"]}
    out = []
    for a, b in m["cards"]:
        n, t = by[a], by[b]
        z = t.looks[t.order[0]]["size"]
        lines = max(1, int(t.room // (z * LINE * 1.1)))
        out.append({"card": f"{a}+{b}", "name_max_chars": n.cap, "lines_max": lines, "chars_per_line": max(3, int(t.rect[4] // z))})
    say = ["How this page hangs together. Keep it so:"]
    for h, c in m["columns"].items():
        pair = dict(m["cards"])
        say.append(f"- column {h}: " + ", ".join(f"{i}+{pair[i]}" for i in c["cards"]) + (f"; below it {', '.join(c['under'])}" if c["under"] else "") + f". All of it is about what {h} names")
    say += [f"- {i} is the heading over {', '.join(ks)}: it says what they have in common, and they are about it" for i, ks in m.get("heads", {}).items()]
    say += [f"- {r} names the row of {', '.join(i)}: every one of them answers it in the same way" for r, i in m["rows"]]
    say.append('Cards are answered in "cards", not in "slots": {"' + out[0]["card"] + '": {"name": "", "lines": ["", ""], "src": ["H1"]}, ...}, every card once. One card is one thing: the lines say what is done, how much and by when for '
               "exactly the thing in its name, from the facts in its src. Give no two cards the same thing and leave none empty. Short words: the limits are measured.")
    return {i for c in m["cards"] for i in c}, out, "\n".join(say)


def spread(page: dict, got: dict) -> dict:
    """"cards" of the answer to the two boxes of each card."""
    m, cards = page.get("map"), got.get("cards") if isinstance(got, dict) else None
    if not m or not cards:
        return got
    if isinstance(cards, list):
        cards = {str(c.get("card") or c.get("id") or ""): c for c in cards if isinstance(c, dict)}
    slots = dict(got.get("slots") or {}) if isinstance(got.get("slots") or {}, dict) else {}
    by = {x.id: x for x in page["slots"]}
    for a, b in m["cards"]:
        c = cards.get(f"{a}+{b}") or cards.get(a) or cards.get(b)
        if not isinstance(c, dict):
            continue
        src = c.get("src") if isinstance(c.get("src"), list) else [c["src"]] if c.get("src") else []
        lines = c.get("lines") or c.get("text") or []
        lines = lines if isinstance(lines, list) else str(lines).split("\n")
        slots[a] = [{"look": by[a].order[0], "text": str(c.get("name") or ""), "src": src}]
        slots[b] = [{"look": by[b].order[0], "text": str(t.get("text") if isinstance(t, dict) else t), "src": src} for t in lines if t]
    return {**got, "slots": slots}


def _bits(t: str) -> set[str]:
    t = re.sub(r"\*\*|==", "", t)
    return {t[i:i + 2] for i in range(len(t) - 1) if re.fullmatch(r"[\u4e00-\u9fff]{2}", t[i:i + 2])} | {w.lower() for w in re.findall(r"[A-Za-z][A-Za-z0-9-]{1,}", t)}


def odd(page: dict, slots: dict, facts: dict, lines: dict | None = None) -> list[str]:
    """lines: the papers, so a fact noted in another language still knows its own words. Empty cards and boxes, cards whose name and lines are not about one thing, and two cards that say the same."""
    out, seen = [], {}
    said_in = lambda v: isinstance(v, list) and any(str(q.get("text") or "").strip() for q in v if isinstance(q, dict))      # noqa: E731
    for a, b in (page.get("map") or {}).get("cards") or []:
        n, t = slots.get(a), slots.get(b)
        if not said_in(n) or not said_in(t):
            if n != {"keep": True} and t != {"keep": True}:
                out.append(f"{a}+{b}: this card is empty and leaves a hole in its row: give it one thing of its own from the facts, or one that another card holds together with something else")
            continue
        name = " ".join(str(q.get("text") or "") for q in n)
        said = " ".join(str(q.get("text") or "") for q in t)
        held = " ".join(facts[i]["text"] + " " + " ".join((lines or {}).get(k, "") for k in facts[i].get("src") or []) for q in [*n, *t] for i in q.get("src") or [] if i in facts)
        want = _bits(name)
        if want and held and not want & (_bits(held) | _bits(said)):
            out.append(f"{b}: its lines are not about its name {a} \"{name[:20]}\": one card, one thing")
        k = re.sub(r"\W", "", said)
        if k and k in seen:
            out.append(f"{b}: says the same as {seen[k]}")
        seen.setdefault(k, b)
    if page.get("map"):                                     # a dense page with bare panels is not the sample's page any more
        inner = {i for c in page["map"]["cards"] for i in c}
        texts = [x.id for x in page["slots"] if x.kind == "text" and x.id not in inner and not x.guide]
        bare = [i for i in texts if not said_in(slots.get(i)) and slots.get(i) != {"keep": True}]
        row = {i for _, r in page["map"]["rows"] for i in r} | {r for r, _ in page["map"]["rows"]}
        if set(bare) & row or len(bare) > len(texts) / 5:
            out.append(f"{', '.join(bare)}: these boxes are empty and leave holes on the page. Give each one short line from the facts: a box in a row answers the question of its row for its column")
    return out


def ink(x, height, width, side) -> tuple | None:
    """Where the words of a box really stand: x, y, w, h in points."""
    s = x.shape
    if x.kind != "text" or x.vertical or not x.was:
        return None
    body = s.text_frame._txBody.find("{http://schemas.openxmlformats.org/drawingml/2006/main}bodyPr")
    ins = [int(body.get(k, d)) / 12700 for k, d in (("lIns", 91440), ("tIns", 45720), ("rIns", 91440), ("bIns", 45720))]
    tall, wide = [], 0
    room = max(8, x.rect[2] - ins[0] - ins[2]) if body.get("wrap") != "none" else 4000
    for t, k in zip(x.was, x.order):
        t = re.sub(r"\*\*|==", "", t)
        z = x.looks[k]["size"]
        tall.append((t, z, *x.looks[k]["air"]))
        wide = max(wide, min(room, width(t, z)))
    h, (x0, t0, w, b) = height(tall, room), x.rect[:4]
    top = {"ctr": t0 + (b - h) / 2, "b": t0 + b - ins[3] - h}.get(body.get("anchor"), t0 + ins[1])
    left = {"ctr": x0 + (w - wide) / 2, "r": x0 + w - ins[2] - wide}.get(side(s.text_frame), x0 + ins[0])
    return left, top, wide, h


def clashes(sample, height, width, side) -> list[tuple[int, str, str, float]]:
    """(page, words, words, how deep in lines) wherever two texts of a deck are printed over each other."""
    out = []
    for n, page in enumerate(sample.pages, 1):
        held = [(x, q) for x in page["slots"] if (q := ink(x, height, width, side))]
        for i, (a, p) in enumerate(held):
            for b, q in held[i + 1:]:
                w, h = min(p[0] + p[2], q[0] + q[2]) - max(p[0], q[0]), min(p[1] + p[3], q[1] + q[3]) - max(p[1], q[1])
                z = min(a.looks[a.order[0]]["size"], b.looks[b.order[0]]["size"])
                if w > z * .8 and h > z * .45:
                    out.append((n, a.was[0][:16], b.was[0][:16], round(h / z, 1)))
    return out
