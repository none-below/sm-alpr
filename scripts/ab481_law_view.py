#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 zero-below
"""
The law view of docs/ab481_report.html: the statute word for word, with the words each
check is about marked, so the page can put its margin notes beside them.

assets/ab481/law_view.json holds the passages as people read them, with cuts. This module
checks every line against our copy of the statute, and finds the same marked words in the
uncut text, so the short view and the whole law can't drift apart:

  groups  the short view's headings, passages and lines
  full    every paragraph that applies to a local agency, uncut
  terms   the words § 7070 defines

A line's text is a list of parts: a string, [words, [elements]] for marked words, or
{"cut": words} where the short view leaves words out, so the page can open them in place. An
element can come with kinds of purchase record, as in "acquisition_after_approval@quote+rfp":
the law has a paragraph for each way of getting equipment, and one check covers them all.
scripts/build_ab481_report.py puts the result in docs/data/ab481/index.json.
"""

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ab481_findings as fnd  # noqa: E402

SECTIONS = ("7070", "7071", "7072", "7074", "7075")  # § 7073 is about state agencies
MARKED = re.compile(r"\[\[([a-z0-9_,@+]+)\|([^\]]+)\]\]")


class LawViewError(ValueError):
    pass


def level(mark: str) -> int:
    """(a) is a subdivision, (1) a paragraph, (A) a subparagraph."""
    return 1 if mark.islower() else 2 if mark.isdigit() else 3


def paragraphs(text: str) -> list[dict]:
    """The statute's paragraphs in order, uncut: {at: "7071(a)(1)(C)", marks: ["C"], text}.
    The sentence that opens a section, before its (a), has no marks."""
    out, path = [], []
    for line in text.replace("\xa0", " ").splitlines():
        if m := re.fullmatch(r"§ (\d+)", line):
            path = [m[1]]
        elif path and path[0] in SECTIONS and line and not line.startswith("["):
            m = re.match(r"((?:\(\w+\) )*)(.+)", line)
            marks = re.findall(r"\w+", m[1])
            path = path if marks else path[:1]
            for mark in marks:
                path = [*path[:level(mark)], mark]
            out.append({"at": path[0] + "".join(f"({p})" for p in path[1:]), "marks": marks, "text": m[2]})
    return out


def depth(p: dict) -> int:
    return level(p["marks"][0]) if p["marks"] else 0


def parse(text: str) -> tuple[str, list[tuple[int, int, list[str]]]]:
    """A line without its marks, and where they were: (start, end, elements)."""
    plain, marks, at = "", [], 0
    for m in MARKED.finditer(text):
        plain += text[at:m.start()]
        marks.append((len(plain), len(plain) + len(m[2]), m[1].split(",")))
        plain += m[2]
        at = m.end()
    return plain + text[at:], marks


def locate(plain: str, whole: str, where: str) -> list[tuple[int, int, int]]:
    """Each stretch of a line between cuts: (start in the line, end, start in the statute)."""
    out, at = [], 0
    for m in re.finditer(r"[^…]+", plain):
        words = m[0].strip()
        if not words:
            continue
        found = whole.find(words, at)
        if found < 0:
            raise LawViewError(f"§ {where}: not in the statute, or out of order: {words!r}")
        start = m.start() + m[0].index(words)
        out.append((start, start + len(words), found))
        at = found + len(words)
    return out


def with_cuts(row: list, spans: list[tuple[int, int, int]], whole: str) -> list:
    """parts(), with each … replaced by the statute's words it stands for. Put back together,
    the parts are the whole paragraph."""
    ends = [0] + [found + end - start for start, end, found in spans]
    starts = [found for _, _, found in spans] + [len(whole)]
    out, n = [], 0 if isinstance(row[0], str) and row[0].startswith("…") else 1
    for p in row:
        if not isinstance(p, str):
            out.append(p)
            continue
        for i, words in enumerate(p.split("…")):
            if i:
                out.append({"cut": whole[ends[n]:starts[n]]})
                n += 1
            # The spaces beside a cut are in the words it stands for.
            words = words[1:] if i and words.startswith(" ") else words
            words = words[:-1] if i < p.count("…") and words.endswith(" ") else words
            if words:
                out.append(words)
    return out


def parts(plain: str, marks: list[tuple[int, int, list[str]]]) -> list:
    out, at = [], 0
    for start, end, elements in sorted(marks):
        if start < at:
            raise LawViewError(f"marks overlap at {plain[start:end]!r}")
        if start > at:
            out.append(plain[at:start])
        out.append([plain[start:end], elements])
        at = end
    return out + ([plain[at:]] if at < len(plain) else [])


def name(at: str, before: str | None) -> str:
    """What a line is called: "§ 7071(a)(1)", or just "(C)" under the line it belongs to."""
    if before and at.startswith(before):
        return at[len(before):]
    up = at[:at.rindex("(")] if "(" in at else ""
    if before and up and before.startswith(up + "("):
        return at[len(up):]
    return f"§ {at}"


def build(view: dict, statute: str, elements: list[dict]) -> dict:
    """The law view's data, checked. elements: the rubric's."""
    paras = paragraphs(statute)
    index = {p["at"]: i for i, p in enumerate(paras)}
    if len(index) != len(paras):
        raise LawViewError("two paragraphs of the statute have the same number")
    placed: dict[str, str] = {}
    kinds: dict[str, set] = {}
    found: dict[int, list] = {}

    def line(row: dict, before: str | None) -> dict:
        if row["at"] not in index:
            raise LawViewError(f"no § {row['at']} in the statute")
        i = index[row["at"]]
        plain, marks = parse(row["text"])
        spans = locate(plain, paras[i]["text"], row["at"])
        for start, end, els in marks:
            span = next((s for s in spans if s[0] <= start and end <= s[1]), None)
            if not span:
                raise LawViewError(f"§ {row['at']}: marked words run over a cut: {plain[start:end]!r}")
            for spec in els:
                e, _, only = spec.partition("@")
                some = set(only.split("+")) if only else set(fnd.SEEKING)
                if e in placed and (not only or some & kinds[e]):
                    raise LawViewError(f"{e} is marked twice, in § {placed[e]} and § {row['at']}")
                kinds[e] = kinds.get(e, set()) | some
                placed[e] = row["at"]
            off = span[2] - span[0]
            found.setdefault(i, []).append((start + off, end + off, els))
        out = {"at": row["at"], "name": name(row["at"], before), "i": i, "parts": with_cuts(parts(plain, marks), spans, paras[i]["text"])}
        return out | {k: row[k] for k in ("lead", "with") if k in row}

    groups = []
    for g in view["groups"]:
        passages = []
        for rows in g["passages"]:
            lines = [line(r, rows[n - 1]["at"] if n else None) for n, r in enumerate(rows)]
            # A list goes on after its last line here: the page says what it leaves out there too.
            end = lines[-1]["i"] + 1
            while lines[0].get("lead") and end < len(paras) and depth(paras[end]) >= max(depth(paras[lines[-1]["i"]]), 1):
                end += 1
            lines[-1]["end"] = end
            passages.append(lines)
        groups.append({"label": g["label"], "passages": passages})

    known = {e["id"]: e["tier"] for e in elements}
    want = {e for e, tier in known.items() if tier in ("requirement", "flag")}
    if want != set(placed):
        raise LawViewError(f"checks not marked in the law: {sorted(want - set(placed))}; marked but not checks: {sorted(set(placed) - want)}")

    for e, some in kinds.items():
        if some != fnd.SEEKING:
            raise LawViewError(f"{e}: no marks for {sorted(fnd.SEEKING - some)}, or unknown kinds {sorted(some - fnd.SEEKING)}")

    full = [{"at": p["at"], "name": "".join(f"({m})" for m in p["marks"]), "depth": depth(p),
             "parts": parts(p["text"], found.get(i, []))} for i, p in enumerate(paras)]

    terms = []
    for t in view["terms"]:
        # A definition can run on into the list under it.
        i = index[t["at"]]
        whole = " ".join([paras[i]["text"], *("".join(f"({m}) " for m in p["marks"]) + p["text"]
                                              for p in paras[i + 1:] if p["at"].startswith(t["at"]))])
        locate(t["words"], whole, t["at"])
        terms.append({"term": t["term"], "at": t["at"], "words": t["words"]})
    return {"groups": groups, "full": full, "terms": terms}


def load(root: Path, elements: list[dict]) -> dict:
    statute = max((root / "law").glob("gov_7070-7075_*.txt")).read_text()
    return build(json.loads((root / "law_view.json").read_text()), statute, elements)


def posted_models(rec: dict, models: list[dict], named: dict) -> dict | None:
    """Which models the policy on the agency's website names, and which of those no approval covers
    under any reading (never_voted_on). The policy_posted finding says whose equipment lists the
    posted text carries (facts.lists). models: the page's rows, one per model
    (build_ab481_report.models). Models the policy should list and doesn't are another check
    (policy_type_description)."""
    r = next((r for r in rec.get("results", []) if r["element"] == "policy_posted" and "lists" in r.get("facts", {})), None)
    if not r:
        return None
    versions = {p["id"]: p for p in rec.get("policy_versions", [])}
    lines = [ln for v in r["facts"]["lists"] for ln in versions[v].get("equipment_listed", [])]
    names = list(dict.fromkeys(ln["type"] for ln in lines if ln["type"]))
    return {"lists": r["facts"]["lists"], "names": [named[m] for m in names],
            "never_voted_on": [m["name"] for m in models if m["assessed"] and m["id"] in names and m["state"] == "not_approved"]}
