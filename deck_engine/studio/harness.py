"""Shared Studio & Engine Harness: intake, spec hygiene, build/floor, QC scoring, repair loop and tab store.

Distilled from Deck Studio, Doc Studio and App Studio so every engine in the family (deck, doc, app, video)
shares one tested implementation instead of copying or cross-importing across siblings:

1. Intake:   dataset/file masking (`tidy_sets`, `grid_sets`, `private_all`, `tables_text`), question cards
             (`normalise_questions`, `answers_text`, `clean_answers`, `settle_choice`), and multi-turn
             conversational slot intake (`IntakeSlot`, `ConversationalIntake`).
2. Spec:     unknown-field checks, leftover placeholder checks, and personal-identifier leak checks.
3. Build/QC: `score_report` (info items cost 0 points; `fails > 0` is not shippable) and `repair_lines`.
4. Iterate:  `candidate_rank` (`(fails, warns, -score)` so tie-breaks never add warnings), `keep_candidate`
             (isolated `try-N/` candidate folders), and `repair_loop`.
5. Store:    `StudioTabStore` for project/version/job CRUD on the shared Studio pool.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import json
import re
import shutil
import traceback
from pathlib import Path
from typing import Callable

from fastapi import HTTPException

from . import data as D
from . import notes, privacy

ID_RX = re.compile(r"^[a-z0-9]{6,32}$")
PLACEHOLDER_RX = re.compile(r"\b(TODO|TBD|XXX)\b|待补|lorem ipsum|\{\{[^{}]*\}\}", re.I)
TITLE_RX = re.compile(r"《([^》]{2,40})》|(?:title|标题|题目)\s*[:：]\s*(.{2,60})", re.I)


# ---------------------------------------------------------------- inputs & privacy

def grid_sets(sets: list[dict]) -> list[dict]:
    return [ds for ds in sets if ds.get("grid")]


def tidy_sets(sets: list[dict]) -> list[dict]:
    return [ds for ds in sets if not ds.get("grid") and ds.get("rows")]


def grid_text(ds: dict) -> str:
    """A form-like sheet rendered as lines: numbered band rows become headings, other rows pipe-delimited."""
    lines = []
    for r in ds.get("grid") or []:
        cells = [str(c).strip() for c in r if c not in (None, "")]
        if not cells:
            continue
        if re.match(r"^\d{1,2}[.、．]\s*\S", cells[0]) and len(cells) <= 3 and len(cells[0]) <= 60:
            lines.append("## " + cells[0].split(" | ")[0])
        elif len(cells) == 1:
            lines.append(cells[0])
        else:
            lines.append(" | ".join(c.replace("\n", " ") for c in cells))
    return "\n".join(lines)


def private_all(sets: list[dict], metas: list[dict]) -> list[dict]:
    out = notes.private_of(metas)
    seen = {(p["kind"], p["value"]) for p in out}
    for ds in sets:
        for p in ds.get("private") or []:
            if (p["kind"], p["value"]) not in seen:
                out.append(p)
                seen.add((p["kind"], p["value"]))
    return out


def tables_text(sets: list[dict], private: list[dict], cap_rows: int = 200, cap_chars: int = 40_000) -> str:
    """Tidy tables as profile and CSV; form-like sheets as masked lines."""
    parts = []
    tidy = tidy_sets(sets)
    if tidy:
        parts.append(D.for_prompt(tidy, cap_rows=cap_rows, cap_chars=cap_chars))
    for ds in grid_sets(sets):
        g = privacy.masked_grid(ds["grid"], (ds.get("private") or []) + private)
        parts.append(f"### Sheet `{ds['name']}` ({ds.get('label', '')}), a form-like sheet as lines\n"
                     + grid_text({"grid": g})[:12_000])
    return "\n\n".join(parts)


def files_raw(root: Path | None, metas: list[dict]) -> list[tuple[str, str]]:
    if not root or not metas:
        return []
    return [(m["name"], notes.text_of(root, m)) for m in metas]


def used_inputs(project: dict, metas: list[dict], sets: list[dict]) -> tuple[list[dict], list[dict]]:
    """Keep the files and datasets the understanding marked `use: true` (or all when unset)."""
    und = project.get("understanding") or {}
    skip_f = {f["file"] for f in und.get("files") or [] if f.get("use") is False}
    skip_d = {d["dataset"] for d in und.get("data") or [] if d.get("use") is False}
    return [m for m in metas if m["id"] not in skip_f], [ds for ds in sets if ds["name"] not in skip_d]


# ---------------------------------------------------------------- intake & questions

def normalise_questions(raw_questions: list | None, limit: int = 4, max_opts: int = 4) -> list[dict]:
    qs = []
    for q in raw_questions or []:
        if not isinstance(q, dict):
            continue
        opts = [str(o)[:120] for o in q.get("options") or [] if str(o).strip()][:max_opts]
        if len(opts) < 2 or not str(q.get("question") or "").strip():
            continue
        rec = q.get("recommended") if isinstance(q.get("recommended"), int) and 0 <= q["recommended"] < len(opts) else 0
        item = {
            "id": f"q{len(qs) + 1}",
            "question": str(q["question"])[:200],
            "options": opts,
            "multi": bool(q.get("multi")),
            "recommended": rec,
        }
        if q.get("slot"):
            item["slot"] = str(q["slot"])[:32]
        qs.append(item)
    return qs[:limit]


def answers_text(und: dict | None, answers: dict | None) -> str:
    if not answers:
        return ""
    lines = []
    seen = set()
    for q in (und or {}).get("questions") or []:
        qid = q["id"]
        slot = q.get("slot")
        a = answers.get(qid)
        if a in (None, "", []) and slot:
            a = answers.get(slot)
            if a not in (None, "", []):
                seen.add(slot)
        if a in (None, "", []):
            continue
        seen.add(qid)
        lines.append(f"- {q['question']} -> {', '.join(str(x) for x in a) if isinstance(a, list) else a}")
    for k, v in answers.items():
        if k in seen or k == "_note" or v in (None, "", []):
            continue
        lines.append(f"- {k} -> {', '.join(str(x) for x in v) if isinstance(v, list) else v}")
    if str(answers.get("_note") or "").strip():
        lines.append(f"- Anything else: {str(answers['_note']).strip()[:2000]}")
    return "## The user's answers (follow them)\n" + "\n".join(lines) if lines else ""


def clean_answers(answers: dict | None, extra_keys: set[str] | None = None, max_keys: int = 16) -> dict:
    allowed = extra_keys or set()
    out = {}
    for k, v in list((answers or {}).items())[:max_keys]:
        ks = str(k)
        if not (re.fullmatch(r"q\d{1,2}|_note", ks) or ks in allowed):
            continue
        if isinstance(v, list):
            out[ks] = [str(x)[:300] for x in v[:8] if str(x).strip()]
        elif v not in (None, ""):
            out[ks] = str(v)[:2000]
    return out


def settle_choice(req_val: str | None, und_val: str | None, answers: dict | None,
                  label_map: dict[str, str], default: str) -> str:
    if req_val and req_val in label_map.values():
        return req_val
    chosen = und_val if und_val in set(label_map.values()) else default
    if not req_val:
        for a in (answers or {}).values():
            for v in (a if isinstance(a, list) else [a]):
                key = str(v or "").strip().lower()
                if key in label_map:
                    return label_map[key]
    return chosen


@dataclass
class IntakeSlot:
    """One slot a conversational engine gathers before building a spec."""
    key: str
    question_en: str
    question_zh: str
    options_en: list[str]
    options_zh: list[str]
    extract: Callable[[str, dict], object | None] | None = None
    default: object = None
    required: bool = True
    multi: bool = False
    recommended: int = 0


@dataclass
class ConversationalIntake:
    """Multi-turn conversational intake: extracts slots from user turns and asks back for missing ones."""
    slots: list[IntakeSlot] = field(default_factory=list)

    def new_state(self, lang: str = "en", initial: dict | None = None) -> dict:
        return {
            "lang": lang if lang in ("zh", "en") else "en",
            "messages": [],
            "slots": {k: v for k, v in (initial or {}).items() if v not in (None, "", [])},
            "ready": False,
        }

    def missing(self, slots_map: dict, required_only: bool = True) -> list[IntakeSlot]:
        return [
            s for s in self.slots
            if (s.required or not required_only) and slots_map.get(s.key) in (None, "", [])
        ]

    def questions_for(self, missing_slots: list[IntakeSlot], lang: str = "en") -> list[dict]:
        zh = lang == "zh"
        out = []
        for i, s in enumerate(missing_slots, 1):
            opts = s.options_zh if zh else s.options_en
            out.append({
                "id": f"q{i}",
                "slot": s.key,
                "question": s.question_zh if zh else s.question_en,
                "options": list(opts),
                "multi": s.multi,
                "recommended": min(s.recommended, max(0, len(opts) - 1)),
            })
        return out

    def apply_answers(self, state: dict, answers: dict | None, pending_questions: list[dict] | None = None) -> dict:
        if not answers:
            return state
        q_by_id = {q["id"]: q.get("slot") for q in (pending_questions or []) if q.get("slot")}
        valid_keys = {s.key for s in self.slots}
        for k, v in answers.items():
            if v in (None, "", []):
                continue
            slot_key = q_by_id.get(k) or (k if k in valid_keys else None)
            if slot_key:
                state["slots"][slot_key] = v
            elif k == "_note":
                state["slots"]["_note"] = str(v).strip()[:2000]
        state["ready"] = len(self.missing(state["slots"], required_only=True)) == 0
        return state

    def turn(self, state: dict, message: str = "", answers: dict | None = None, settle: bool = False) -> dict:
        """Advance conversation by one user turn; return updated state with `questions`, `missing`, `reply`."""
        msg = (message or "").strip()
        if msg:
            if not state["messages"] and re.search(r"[\u3400-\u9fff]", msg):
                if len(re.findall(r"[\u3400-\u9fff]", msg)) > len(msg) * 0.15:
                    state["lang"] = "zh"
            state["messages"].append({"role": "user", "text": msg})
            state["slots"].setdefault("brief", msg)
            for s in self.slots:
                if s.extract is not None:
                    val = s.extract(msg, state["slots"])
                    if val not in (None, "", []):
                        state["slots"][s.key] = val
        if answers:
            self.apply_answers(state, answers, state.get("questions"))
        if settle:
            for s in self.slots:
                if state["slots"].get(s.key) in (None, "", []) and s.default not in (None, "", []):
                    state["slots"][s.key] = s.default
        missing = self.missing(state["slots"], required_only=True)
        qs = self.questions_for(missing, state["lang"])
        state["questions"] = qs
        state["missing"] = [s.key for s in missing]
        state["ready"] = len(missing) == 0
        zh = state["lang"] == "zh"
        if state["ready"]:
            reply = ("信息已齐备，正在生成分镜与成片草稿。" if zh
                     else "Got everything needed. Ready to build the storyboard and render a draft.")
        else:
            asked = "、".join(s.key for s in missing[:4]) if zh else ", ".join(s.key for s in missing[:4])
            reply = (f"还需要确认几个关键细节（{asked}），可直接回复或点击选项：" if zh
                     else f"Before building the storyboard, let's pin down {asked}:")
        state["reply"] = reply
        if msg or answers:
            state["messages"].append({"role": "assistant", "text": reply, "questions": qs})
        return state


# ---------------------------------------------------------------- spec hygiene & governance scoring

def has_placeholder(obj) -> bool:
    blob = obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False)
    return bool(PLACEHOLDER_RX.search(blob))


def unknown_fields(obj: dict, allowed: set[str], where: str = "") -> list[str]:
    if not isinstance(obj, dict):
        return []
    prefix = f"{where}." if where else ""
    known = ", ".join(sorted(allowed))
    return [f"{prefix}{k}: unknown field (expected one of: {known})" for k in obj if k not in allowed]


def leaks_in_blob(blob: str, private: list[dict], id_kinds: set[str] | None = None) -> list[dict]:
    kinds = id_kinds if id_kinds is not None else privacy.IDS
    return [{"kind": p["kind"], "masked": p["masked"]} for p in private
            if p.get("kind") in kinds and len(p.get("value") or "") >= 4 and p["value"] in blob]


def repair_lines_from_issues(issues: list[dict], limit: int = 40) -> list[str]:
    fails = [x for x in issues if x.get("severity") == "fail"]
    warns = [x for x in issues if x.get("severity") == "warn"]
    ordered = fails + warns
    lines = []
    for x in ordered[:limit]:
        loc = x.get("where") or x.get("file") or x.get("path") or ""
        prefix = f"[{x.get('severity', 'fail').upper()} {x.get('rule', 'check')}]"
        if loc:
            prefix += f" ({loc})"
        fix = f" -> Fix: {x['fix']}" if x.get("fix") else ""
        lines.append(f"{prefix} {x.get('msg', '')}{fix}")
    return lines


def score_report(issues: list[dict], fail_cost: int = 20, warn_cost: int = 4, extra: dict | None = None) -> dict:
    """Standard governance report. `info` items cost 0 points; `fails > 0` forces `ok: False`."""
    fails = sum(1 for x in issues if x.get("severity") == "fail")
    warns = sum(1 for x in issues if x.get("severity") == "warn")
    infos = sum(1 for x in issues if x.get("severity") == "info")
    score = max(0, 100 - fail_cost * fails - warn_cost * warns)
    if fails > 0:
        score = min(score, 49)
    rep = {
        "ok": fails == 0,
        "score": score,
        "fails": fails,
        "warns": warns,
        "info": infos,
        "issues": issues,
        "repair": repair_lines_from_issues(issues),
    }
    if extra:
        rep.update(extra)
    return rep


# ---------------------------------------------------------------- build, QC & iterate loop

def candidate_rank(cand: dict) -> tuple[int, int, float]:
    """Lower is better: fewest fails first, then fewest warnings, then highest score."""
    rep = cand.get("report") or {}
    return (int(rep.get("fails", 999)), int(rep.get("warns", 999)), -float(rep.get("score", 0)))


def keep_candidate(best_dir: Path, out_dir: Path, names: tuple[str, ...],
                   shot_src_dir: str | None = None, shot_glob: str = "*.png", shot_dest: str = "shot.png") -> None:
    """Promote `best_dir/<name>` into `out_dir/<name>` and delete `try-*` scratch directories."""
    out_dir.mkdir(parents=True, exist_ok=True)
    for name in names:
        src = best_dir / name
        dst = out_dir / name
        if dst != src:
            shutil.rmtree(dst, ignore_errors=True)
            if dst.is_file():
                dst.unlink(missing_ok=True)
            if src.is_dir():
                shutil.move(str(src), str(dst))
            elif src.is_file():
                shutil.copy2(src, dst)
    for d in out_dir.glob("try-*"):
        shutil.rmtree(d, ignore_errors=True)
    if shot_src_dir and (out_dir / shot_src_dir).is_dir():
        shots = sorted((out_dir / shot_src_dir).glob(shot_glob))
        if shots:
            shutil.copy2(shots[0], out_dir / shot_dest)


def repair_loop(best: dict, max_rounds: int,
                ask_fn: Callable[[int, dict], dict | None],
                make_fn: Callable[[dict, int], dict],
                stage: Callable | None = None,
                actor: str = "model") -> tuple[dict, int]:
    """Run up to `max_rounds` repair iterations while `best` has fails; keep strictly best candidate."""
    stage = stage or (lambda *a, **k: None)
    rounds = 0
    while int((best.get("report") or {}).get("fails", 0)) > 0 and rounds < max_rounds:
        rounds += 1
        n_fails = best["report"]["fails"]
        stage("check", "running", f"repair round {rounds}: {n_fails} problem(s) sent back to {actor}")
        cand_spec = ask_fn(rounds, best)
        if cand_spec is None:
            continue
        cand = make_fn(cand_spec, rounds)
        if candidate_rank(cand) <= candidate_rank(best):
            best = cand
    return best, rounds


# ---------------------------------------------------------------- Studio tab store & jobs

class StudioTabStore:
    """Project, version and background-job store shared by Doc Studio, App Studio and Video Studio."""

    def __init__(self, subdir: str, engine_name: str, stages: dict[str, list[tuple[str, str]]],
                 project_noun: str = "project", version_noun: str = "version"):
        self.subdir = subdir
        self.engine_name = engine_name
        self.stages = stages
        self.project_noun = project_noun
        self.version_noun = version_noun

    def _deck(self):
        from . import app as deck
        return deck

    def root(self) -> Path:
        return self._deck().STORE / self.subdir

    def pdir(self, pid: str) -> Path:
        if not ID_RX.match(pid or ""):
            raise HTTPException(404, {"error": "not found"})
        d = self.root() / pid
        if not (d / "project.json").is_file():
            raise HTTPException(404, {"error": f"no such {self.project_noun}"})
        return d

    def project(self, pid: str) -> dict:
        return self._deck()._read(self.pdir(pid) / "project.json")

    def save(self, pid: str, p: dict) -> None:
        deck = self._deck()
        p["updated"] = deck._now()
        deck._write(self.root() / pid / "project.json", p)

    def sets(self, pid: str, p: dict | None = None) -> list[dict]:
        deck = self._deck()
        p = p or self.project(pid)
        return [ds for ds in (deck._read(self.pdir(pid) / "data" / f"{n}.json") for n in p.get("datasets") or []) if ds]

    def nroot(self, pid: str) -> Path:
        return self.pdir(pid) / "notes"

    def notes(self, pid: str, p: dict | None = None) -> list[dict]:
        p = p or self.project(pid)
        return [m for m in (notes.load(self.nroot(pid), nid) for nid in p.get("notes") or []) if m]

    def find_version(self, vid: str) -> tuple[str, Path]:
        if not ID_RX.match(vid or ""):
            raise HTTPException(404, {"error": "not found"})
        for d in self.root().glob(f"*/versions/{vid}"):
            if (d / "meta.json").is_file():
                return d.parent.parent.name, d
        raise HTTPException(404, {"error": f"no such {self.version_noun}"})

    def job(self, kind: str, pid: str, label: str) -> dict:
        deck = self._deck()
        j = {
            "id": deck._new_id(),
            "kind": kind,
            "engine": self.engine_name,
            "project": pid,
            "label": label,
            "status": "running",
            "created": deck._now(),
            "result": None,
            "error": None,
            "stages": [{"key": k, "label": t, "state": "pending", "detail": "", "ms": None} for k, t in self.stages[kind]],
        }
        with deck.LOCK:
            deck.JOBS[j["id"]] = j
            for x in sorted(deck.JOBS.values(), key=lambda x: x["created"])[:-200]:
                deck.JOBS.pop(x["id"], None)
        return j

    def launch(self, j: dict, fn: Callable, *args, known_errors: tuple[type[BaseException], ...] = ()) -> dict:
        deck = self._deck()
        stage = deck._stager(j)

        def run():
            try:
                j["result"] = fn(stage, *args)
                j["status"] = "done"
            except known_errors as e:
                deck._fail(j, stage, "; ".join(e.errors[:6]) if hasattr(e, "errors") else str(e))
            except Exception as e:
                traceback.print_exc()
                deck._fail(j, stage, f"unexpected error: {type(e).__name__}: {str(e)[:300]}")

        deck.POOL.submit(run)
        return {"job": j["id"]}
