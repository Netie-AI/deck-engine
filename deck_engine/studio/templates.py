"""Department starter templates: a preset brief, a storyline, fictional sample data and a recipe.

A template is a folder in studio/templates/<id>/ with template.json and the CSV files it names.
The recipe is a deck spec written the way the model writes one: blocks bound to the datasets by
name, figures in text as {{dataset.column}} references, derived datasets for totals and shares.
So a template deck goes through the same binding, figure guard and governance as any other deck,
and it needs no model: one click gives a full deck. Every dataset is fictional and says so.

template.json:
    {"id", "dept", "name", "blurb", "audience", "brief", "source", "pack", "density",
     "datasets": [{"file": "x.csv", "label": "... (fictional)"}],
     "evidence": ["what proves slide 1", ...],        # one per recipe slide, shown in the storyline
     "spec": {...}}                                  # the recipe
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path

from .. import sources
from . import data as D

TDIR = Path(__file__).resolve().parent / "templates"
ID = re.compile(r"^[a-z0-9-]{2,40}$")
FICTIONAL = re.compile(r"fictional|example|示例|虚构", re.I)


class TemplateError(ValueError):
    pass


def _load(tid: str) -> dict:
    if not ID.match(tid or ""):
        raise TemplateError(f"no template '{tid}'")
    f = TDIR / tid / "template.json"
    if not f.is_file():
        raise TemplateError(f"no template '{tid}'")
    t = json.loads(f.read_text(encoding="utf-8"))
    t["id"] = tid
    return t


def ids() -> list[str]:
    return sorted(p.parent.name for p in TDIR.glob("*/template.json"))


def catalog() -> list[dict]:
    """What the gallery shows: no rows, no recipe."""
    out = []
    for tid in ids():
        t = _load(tid)
        spec = t.get("spec") or {}
        out.append({"id": tid, "dept": t.get("dept", ""), "name": t.get("name", ""), "blurb": t.get("blurb", ""),
                    "pack": t.get("pack") or (spec.get("style") or {}).get("pack"), "slides": len(spec.get("slides") or []),
                    "datasets": [d.get("label", d.get("file")) for d in t.get("datasets") or []],
                    "outline": [_plain(s.get("title", "")) for s in spec.get("slides") or []][:12]})
    order = ["Finance", "Sales", "Operations", "HR", "Product"]
    return sorted(out, key=lambda t: (order.index(t["dept"]) if t["dept"] in order else 99, t["name"]))


def _plain(s: str) -> str:
    return re.sub(r"==|\*\*", "", str(s or "")).replace("\n", " ").strip()


def datasets(t: dict) -> list[dict]:
    taken: set[str] = set()
    out = []
    for d in t.get("datasets") or []:
        f = TDIR / t["id"] / d["file"]
        made = D.parse(d["file"], f.read_bytes(), taken)
        for ds in made:
            ds["label"] = d.get("label") or ds["label"]
            if not FICTIONAL.search(ds["label"]):
                raise TemplateError(f"{t['id']}: dataset '{ds['label']}' must say it is fictional")
        out.extend(made)
    return out


def resolve(spec: dict, sets: list[dict]) -> dict:
    """The recipe with every reference filled from the sample rows (titles as the storyline shows them)."""
    from .build import bind
    bound, _, _ = bind(spec, sets)
    return bound


def instantiate(tid: str) -> dict:
    """{datasets, brief, style, outline, recipe, title} for a new project."""
    t = _load(tid)
    sets = datasets(t)
    spec = copy.deepcopy(t["spec"])
    try:
        bound = resolve(spec, sets)
    except sources.DataError as e:
        raise TemplateError(f"{tid}: the recipe does not bind to its sample data: {e.errors[:3]}") from None
    ev = list(t.get("evidence") or [])
    slides = []
    titles, messages = [], []
    for i, (raw, b) in enumerate(zip(spec["slides"], bound["slides"])):
        titles.append(str(b.get("title") or ""))
        messages.append(str(b.get("message") or ""))
        slides.append({"kicker": str(b.get("kicker") or ""), "layout": raw.get("layout", "auto"), "title": titles[-1],
                       "message": messages[-1], "evidence": ev[i] if i < len(ev) else "", "ref": i})
    title = str((bound.get("meta") or {}).get("title") or "")
    answer = str(t.get("answer") or "")
    if "{{" in answer:   # the answer may cite figures too: filled the same way as a title
        answer = str(resolve({**spec, "meta": {**(spec.get("meta") or {}), "title": answer}}, sets)["meta"]["title"])
    brief = {"brief": t.get("brief", ""), "audience": t.get("audience", ""), "lang": (spec.get("meta") or {}).get("lang") or "",
             "source": t.get("source", ""), "slides": None}
    style = {"pack": t.get("pack") or (spec.get("style") or {}).get("pack") or "consult",
             "density": t.get("density") or (spec.get("style") or {}).get("density") or "dense"}
    return {"datasets": sets, "brief": brief, "style": style, "title": title,
            "outline": {"title": title, "answer": answer, "slides": slides},
            "recipe": {"template": tid, "spec": spec, "titles": titles, "messages": messages, "title": title}}
