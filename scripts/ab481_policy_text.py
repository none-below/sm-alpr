#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 zero-below
"""The words of each AB 481 policy, saved so an approved one and a posted one can be compared.

  uv run python scripts/ab481_policy_text.py                 save the text of every policy that says where it is
  uv run python scripts/ab481_policy_text.py san-mateo-pd    one or more agencies, by key
  uv run python scripts/ab481_policy_text.py --check         say what's missing or out of date; write nothing

A policy version with `text: {"source", "pages"}` gets one file, <root>/policy_text/<key>/<version>.txt:
where it came from, then the policy with one paragraph to a line, a [p. N] line where each page starts,
and "== Equipment list ==" where the list attached to it starts. Nothing is retyped: the words are the
PDF's own text layer, from a copy whose sha256 matches the record (the quote checker's cache,
scripts/ab481_verify_quotes.py). A scan has no text layer, so it can't be compared. Page headers, footers
and list marks standing alone are left out, and saving a text lists them. Read that list: a line of the
policy in it would show up as a change nobody made.

comparisons() pairs each posted policy no vote covers with the one approved before it, and compare()
finds what differs. scripts/build_ab481_report.py puts both on the page. Spacing, line breaks, capitals and punctuation
don't count, and neither does the policy's own number (709.6 and 706.6 are the same section).
"""

import argparse
import difflib
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ab481_findings as fnd  # noqa: E402
import ab481_store as store  # noqa: E402

FOLDER = "policy_text"
HEAD = re.compile(r"^(\d{3})(\.\d+(?:\.\d+)*) (?=[A-Z])")  # 709.1.1 DEFINITIONS
FIELD = re.compile(r"^(?:Equipment (?:Name|Type)|Common Name): *(.+?)(?: *[-–] *CA Gov.*)?$")  # an entry of an equipment list, where the entries say so
NUMBERED = re.compile(r"^(\d{1,2}\. [A-Z0-9][^:]{2,80}): (?=(?:\S+ ){5})")  # and where they're only numbered
PART = re.compile(r"^== (.+) ==$")  # our own line, where an attachment starts
MARK = re.compile(r"^(?:[•▪◦*-]|\(?(?:[a-z]|[ivx]{1,4}|\d{1,2})[.)])$")
STARTS = re.compile(r"^(?:[•▪◦]|\(?(?:[a-z]|[ivx]{1,4}|\d{1,2})[.)] |[A-Z][\w’'/ -]{2,45}:(?: |$))")
LEAD = re.compile(r"^(?:[•▪◦]|\(?(?:[a-z]|[ivx]{1,4}|\d{1,2})[.)]) ")
RUNNING = re.compile(r"^(?:Copyright Lexipol|Published with permission|\d+ of \d+$|\*+DRAFT\*+$|Policy$|POLICIES$|\d{3}$|(?:EXHIBIT|ATTACHE?MENT) [A-Z]$|Military Equipment$|Attachments?$|Attachment: Attachment |(?:[A-Z][\w ]{3,40} )?\d{1,2}\.[a-z]$|[\w .&’'-]+\.pdf(?: - \d+)?$|[A-Z][\w ]{3,40} - \d+$)")
TITLE = re.compile(r"[^:.;]{3,120}")
FIELD_NAME = re.compile(r"^[A-Z][\w/' ]{2,40}:$")
ISLAND = 3  # fewer words than this in common between two changes read as part of the change


def path_of(key: str, version: str, root: Path = store.AB481) -> Path:
    return root / FOLDER / key / f"{version}.txt"


# --- taking the text out of a document ------------------------------------------

def _shape(line: str) -> str:
    return re.sub(r"\d+", "#", line)


def paragraphs(pages: dict[int, str], ranges: list[list[int]], dropped: list[str] | None = None) -> list[tuple[int, str]]:
    """(page, paragraph) for each one, without what the page itself repeats. dropped: gets each line left out."""
    lines = {n: [re.sub(r"\s+", " ", x).strip() for x in t.replace("\u00ad", "").splitlines()] for n, t in pages.items()}
    # A field's name on one line and its value on the next are one line.
    for ls in lines.values():
        for i in range(len(ls) - 1, 0, -1):
            if FIELD_NAME.match(ls[i - 1]) and ls[i] and not MARK.match(ls[i]) and not re.search(r":(?: |$)", ls[i]):
                ls[i - 1:i + 1] = [f"{ls[i - 1]} {ls[i]}"]
    solid = {n: [x for x in ls if x] for n, ls in lines.items()}
    # A short line near the top or bottom of most pages of one part, and three at least, is a header or
    # footer. A few pages can start with the same title. A line that cites the law, names a field
    # ("Lifespan:") or ends a sentence could be the policy itself.
    edge = {n: {_shape(x) for x in [*ls[:6], *ls[-4:]] if len(x) < 80 and "§" not in x and not re.search(r"[a-z]{2}[.,;]$", x) and not re.search(r"^[A-Z][\w/' ]{2,40}:", x) or x.startswith("Attachment:")}
            for n, ls in solid.items()}
    running: set[str] = set()
    for a, b in ranges:
        part = [n for n in pages if a <= n <= b]
        seen = Counter(s for n in part for s in edge[n])
        running |= {s for s, c in seen.items() if c >= max(3, 0.75 * len(part))}
    out: list[list] = []
    last, number = "", 0
    for n, ls in lines.items():
        own = [not (RUNNING.match(x) or _shape(x) in running & edge[n]) for x in ls]
        body = [x for x, keep in zip(ls, own) if keep]
        if dropped is not None:
            dropped += [x for x, keep in zip(ls, own) if not keep]
        wide = max((len(x) for x in body), default=0)
        gap, first = False, True
        for x in body:
            if not x:
                gap = True
                continue
            # A number is a list mark if it's next in a list. "quantity / 2." and "(fund / 7) account" aren't.
            counts = re.match(r"(\d{1,2})[.)](?: |$)", x)
            listed = not counts or int(counts[1]) in (1, number + 1)
            number = int(counts[1]) if counts and listed else number
            if listed and MARK.match(x):
                gap = first = False
                out.append([n, ""])
                continue
            before = out[-1][1] if out else ""
            ends = before.endswith((".", ":", "?", "!", ";", "”", '"'))
            # Text runs on over a page break or a stray gap when the sentence isn't finished.
            new = (not out or HEAD.match(x) or HEAD.match(before) and x[:1].isupper() or listed and STARTS.match(x)
                   or re.search(r": (?:None|N/A|TBD)$", before)
                   or (before and ends and (gap or first or len(last) < 0.8 * wide))
                   or (before and gap and not first and x[:1].isupper() and not before.endswith(",")))
            if new and before:
                out.append([n, x])
            elif out:
                if not before:
                    out[-1][0] = n
                out[-1][1] = f"{before} {x}".strip()
            else:
                out.append([n, x])
            last = x
            gap = first = False
    done = [(n, re.sub(r"\s+", " ", re.sub(r"(?<=[a-z]):(?=[A-Z])", ": ", t))) for n, t in out if _bare(t)]
    # Anything above the first heading on its page is the title.
    first = next((i for i, (_, t) in enumerate(done) if HEAD.match(t)), 0)
    if not done or done[first][0] != done[0][0]:
        first = 0
    if dropped is not None:
        dropped += [t for _, t in done[:first]]
    return done[first:]


def read(path: Path) -> list[tuple[int, str]]:
    """The paragraphs of a saved text, with the page each starts on."""
    out, page = [], 0
    for line in path.read_text().splitlines():
        if m := re.match(r"\[p\. (\d+)\]$", line):
            page = int(m[1])
        elif line and not line.startswith("# "):
            out.append((page, line))
    return out


def page_list(ranges: list[list[int]]) -> list[int]:
    return [n for a, b in ranges for n in range(a, b + 1)]


def header(where: dict, src: dict) -> list[str]:
    return [f"# source: {where['source']}", f"# sha256: {(src.get('archive') or {}).get('sha256', '')}",
            f"# pages: {', '.join(f'{a}-{b}' for a, b in where['pages'])}"]


def render(where: dict, src: dict, paras: list[tuple[int, str]]) -> str:
    lines = header(where, src)
    page, starts = None, [a for a, _ in where["pages"][0 if where.get("only") == "equipment_list" else 1:]]
    for n, text in paras:
        while starts and n >= starts[0]:
            lines.append("== Equipment list ==")
            starts.pop(0)
        if n != page:
            lines.append(f"[p. {n}]")
            page = n
        lines.append(text)
    return "\n".join(lines) + "\n"


def problems(key: str, rec: dict, root: Path = store.AB481) -> list[str]:
    """Policies whose saved text is missing, or isn't from the document and pages the record gives."""
    out, sources = [], {s["id"]: s for s in rec["sources"]}
    for v in rec.get("policy_versions", []):
        if not (where := v.get("text")):
            continue
        p = path_of(key, v["id"], root)
        if where["source"] not in sources:
            out.append(f"{key}: policy_versions[{v['id']}]: text names no source {where['source']!r}")
        elif not p.is_file() or p.read_text().splitlines()[:3] != header(where, sources[where["source"]]):
            out.append(f"{p}: {'out of date' if p.is_file() else 'missing'}: run scripts/ab481_policy_text.py {key}")
    return out


# --- comparing two ---------------------------------------------------------------

def _bare(s: str) -> str:
    return re.sub(r"[\W_]+", "", s.lower())


def _key(text: str) -> str:
    return _bare(LEAD.sub("", HEAD.sub(r"\2 ", text)))


def _spelled(text: str) -> int:
    """How many letters stand alone in it: "d e s i g n e d"."""
    return len(re.findall(r"(?<!\S)[b-hj-zB-HJ-Z](?!\S)", text))


def _words(paras: list[tuple[int, str]]) -> list[tuple[str, str]]:
    """(as compared, as shown) for each word; a paragraph break is shown and never compared."""
    out = []
    for i, (_, text) in enumerate(paras):
        shown = text.split(" ")
        for j, w in enumerate(shown):
            m = HEAD.match(text) if j == 0 else None
            # The mark in front of a list item isn't compared: PDFs often store them apart from the words.
            out.append((_bare(m[2]) if m else "" if j == 0 and LEAD.match(text) else _bare(w), ("\n" if i and not j else "") + w))
    return [(k, w) for k, w in out if w.strip()]


def _join(ws: list[tuple[str, str]]) -> str:
    return re.sub(r" ?\n", "\n", " ".join(w for _, w in ws))


def _merge(ops: list[list]) -> list[list]:
    out: list[list] = []
    for t, new, old in ops:
        if out and out[-1][0] == t:
            out[-1][1] += new
            out[-1][2] += old
        else:
            out.append([t, list(new), list(old)])
    return out


def word_ops(a: list[tuple[int, str]], b: list[tuple[int, str]]) -> list[list[str]]:
    """[["=", words], ["-", only in a], ["+", only in b], …] in reading order."""
    wa, wb = _words(a), _words(b)
    ops: list[list] = []
    for tag, i, j, k, m in difflib.SequenceMatcher(None, [x for x, _ in wa], [x for x, _ in wb], autojunk=False).get_opcodes():
        old, new = wa[i:j], wb[k:m]
        if tag == "equal" or "".join(k for k, _ in old) == "".join(k for k, _ in new):  # the same but for spaces, punctuation or list marks
            ops.append(["=", new, old])
        else:
            ops.append(["~", new, old])
    ops = _merge(ops)
    # "the" left standing between two rewritten halves of a sentence only makes it harder to read.
    for n in range(1, len(ops) - 1):
        if ops[n][0] == "=" and sum(bool(k) for k, _ in ops[n][1]) < ISLAND and "\n" not in _join(ops[n][1]):
            ops[n][0] = "~"
    joined = _merge(ops)
    out = []
    for t, new, old in joined:
        out += [["=", _join(new)]] if t == "=" else [x for x in (["-", _join(old)], ["+", _join(new)]) if x[1]]
    return out


def _settle(ops: list[list[str]], a: list[str], b: list[str]) -> list[list[str]]:
    """Words in both texts as many times as each other only moved. (PDFs also store the words of one page
    in different orders.) They aren't missing from either, so they aren't called a change. a, b: the keys
    of every paragraph in the two texts."""
    all_a, all_b = "".join(a), "".join(b)
    out: list[list[str]] = []
    for t, text in ops:
        for i, x in enumerate([text] if t == "=" else text.split("\n")):
            if not x.strip():
                continue
            k, own, other, whole = _key(x), all_a, all_b, a
            if t == "+":
                own, other, whole = all_b, all_a, b
            # A few words in common mean little unless they're a whole paragraph, such as a title.
            moved = t != "=" and len(k) >= (16 if k in whole else 25) and 0 < own.count(k) == other.count(k)
            if moved and t == "-":
                continue
            kind, x = "=" if moved else t, ("\n" if i else "") + x
            if out and out[-1][0] == kind:
                out[-1][1] += x if x.startswith("\n") else f" {x}"
            else:
                out.append([kind, x])
    return out


def sections(paras: list[tuple[int, str]], entries: re.Pattern) -> list[tuple[str | None, list[tuple[int, str]]]]:
    """(name, paragraphs) for each part of a text: a numbered section, or one entry of its equipment list."""
    out: list = [(None, [])]
    for p in paras:
        if m := PART.match(p[1]):
            out.append((m[1], []))
            continue
        m = entries.match(p[1])
        if HEAD.match(p[1]) or m:
            # The title printed above an entry goes with it, not with the entry before.
            title: list = []
            while m and entries is FIELD and (above := out[-1][1]) and TITLE.fullmatch(above[-1][1]) and not HEAD.match(above[-1][1]):
                title.insert(0, above.pop())
            out.append(((m[1] if m else p[1])[:90], title))
        out[-1][1].append(p)
    return [s for s in out if s[1]]


def _pairs(a: list, b: list) -> dict[int, int]:
    """Which section of a is which section of b: the same name first, then the same words. Two entries
    can share a name (three agencies' "Unmanned Aerial Systems"), so the closest words settle it."""
    name = lambda s: _bare(re.sub(r"^[\d.]+ ", "", s[0] or ""))
    bag = [[Counter(k for k, _ in _words(ps) if k) for _, ps in side] for side in (a, b)]
    close = {(i, j): sum((x & y).values()) / max(1, sum(x.values()), sum(y.values())) for i, x in enumerate(bag[0]) for j, y in enumerate(bag[1])}
    number = lambda s: m[2] if (m := HEAD.match(s[0] or "")) else None
    tests = [lambda i, j: name(a[i]) == name(b[j]), lambda i, j: number(a[i]) and number(a[i]) == number(b[j]) and close[i, j] > 0.2,
             lambda i, j: close[i, j] > 0.5]
    out: dict[int, int] = {}
    for test in tests:
        for i, j in sorted(close, key=lambda x: (-close[x], abs(x[0] - x[1]))):
            if i not in out and j not in out.values() and test(i, j):
                out[i] = j
    return out


def only(paras: list[tuple[int, str]], part: str | None) -> list[tuple[int, str]]:
    """The policy without its equipment list, or the list without the policy."""
    at = next((i for i, (_, t) in enumerate(paras) if PART.match(t)), len(paras))
    return paras[:at] if part == "policy" else paras[at:] if part == "equipment_list" else paras


def compare(a: list[tuple[int, str]], b: list[tuple[int, str]]) -> dict:
    """What differs between an approved text and a posted one. `parts`, in the posted one's order, are runs
    of paragraphs that match ({"same": [...]}) and changes ({"ops": [...]}), each with its section and the
    page it's on in each document."""
    entries = FIELD if any(FIELD.match(t) for _, t in [*a, *b]) else NUMBERED
    ka, kb = ([_key(t) for _, t in x if not PART.match(t)] for x in (a, b))
    sa, sb = sections(a, entries), sections(b, entries)
    pair = _pairs(sa, sb)
    # Each posted section with its approved one; an approved one that's gone goes after the one it followed.
    order = [(None, j) for j in range(len(sb))]
    for i, j in pair.items():
        order[order.index((None, j))] = (i, j)
    for i in range(len(sa)):
        if i not in pair:
            after = next((n for n, (x, _) in enumerate(order) if x == i - 1), -1) if i else -1
            order.insert(after + 1, (i, None))
    parts: list[dict] = []
    for i, j in order:
        old_all, new_all = sa[i][1] if i is not None else [], sb[j][1] if j is not None else []
        head = (sb[j] if j is not None else sa[i])[0]
        x, y = [_key(t) for _, t in old_all], [_key(t) for _, t in new_all]
        for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, x, y, autojunk=False).get_opcodes():
            old, new = old_all[i1:i2], new_all[j1:j2]
            ops = [["=", ""]] if tag == "equal" else _settle(word_ops(old, new), ka, kb)
            if any(t != "=" for t, _ in ops):
                has = {t for t, _ in ops}
                parts.append({"ops": ops, "head": head, "approved": old[0][0] if old and has & {"=", "-"} else None,
                              "posted": new[0][0] if new and has & {"=", "+"} else None})
            elif new:
                if not parts or "same" not in parts[-1]:
                    parts.append({"same": []})
                # Some PDFs store a line letter by letter. The other copy of the same words is easier to read.
                parts[-1]["same"] += [min((t, u), key=_spelled) for (_, t), (_, u) in zip(new, old if tag == "equal" else new)]
    count = lambda ps: sum(len(t.split()) for _, t in ps if not PART.match(t))
    return {"words": [count(a), count(b)], "changes": sum("ops" in p for p in parts), "parts": parts}


def comparisons(key: str, rec: dict, root: Path = store.AB481) -> dict[str, dict]:
    """For each posted policy version no vote covers: the one approved before we last saw it, where to read
    each, and `text`, what differs, if both have their words saved."""
    sources, versions = {s["id"]: s for s in rec["sources"]}, {v["id"]: v for v in rec.get("policy_versions", [])}
    dated = lambda c: fnd.last_day(sources[c["source"]].get("date") or "0000")

    def document(v: dict, part: str | None) -> dict:
        """The page to open: where the compared text starts, else the newest copy's first page on file."""
        if where := v.get("text"):
            return {"source": where["source"], "page": where["pages"][-1 if part == "equipment_list" else 0][0]}
        newest = max(map(dated, v["sources"]))
        return min((c for c in v["sources"] if dated(c) == newest), key=lambda c: c.get("page") or 0)

    out = {}
    for v in fnd.without_vote(rec):
        seen = max([v["date"], *map(dated, v["sources"])])
        voted = [a for a in fnd.adopted_events(rec) if a.get("policy_version") and a["adopted"] <= seen]
        if not voted:
            continue
        old = versions[voted[-1]["policy_version"]]
        part = next((x["text"]["only"] for x in (old, v) if x.get("text", {}).get("only")), None)
        a, b = document(old, part), document(v, part)
        out[v["id"]] = {"policy_version": old["id"], "adopted": voted[-1]["adopted"],
                        "approved": {k: a[k] for k in ("source", "page") if k in a}, "posted": {k: b[k] for k in ("source", "page") if k in b}}
        if old.get("text") and v.get("text"):
            unseen = {t for c in old.get("costs", []) if c.get("hidden") for t in c.get("types", [])}
            text = compare(*(only(read(path_of(key, x["id"], root)), part) for x in (old, v)))
            for p in text["parts"]:
                if "ops" in p:
                    gone = _bare(" ".join(t for s, t in p["ops"] if s == "-"))
                    if gone and any(e["type"] in unseen and gone in _bare(e["as_written"]) for e in old.get("equipment_listed", [])):
                        p["hidden"] = True  # in the file's text, but its page doesn't show it
                    p |= {side: p[side] and {"source": c["source"], "page": p[side]} for side, c in (("approved", a), ("posted", b))}
            out[v["id"]] |= {"changes": text["changes"], **({"only": part} if part else {}), "text": text}
    return out


# --- command line ------------------------------------------------------------------

def main() -> int:
    import ab481_verify_quotes as quotes
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("agency", nargs="*")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--docs", action="append", default=[], type=Path)
    ap.add_argument("--no-fetch", action="store_true")
    ap.add_argument("--cache", type=Path, default=Path("~/.cache/sm-alpr/ab481-docs"))
    args = ap.parse_args()
    docs = quotes.Docs(args.cache.expanduser(), args.docs, not (args.no_fetch or args.check), False)
    bad, wanted = 0, set()
    for key, rec in store.load_agencies().items():
        if args.agency and key not in args.agency:
            continue
        for v in rec.get("policy_versions", []):
            if not (where := v.get("text")):
                continue
            out = path_of(key, v["id"])
            wanted.add(out)
            src = next(s for s in rec["sources"] if s["id"] == where["source"])
            doc, status = docs.locate(src)
            if not doc:
                if not out.exists() or not args.check:
                    print(f"{key} {v['id']}: no text saved, and no copy of the document ({status})")
                    bad += not out.exists()
                continue
            mode = "layout" if where.get("layout") else "raw"
            pages = {n: docs.text(doc, n, mode) for n in page_list(where["pages"])}
            dropped: list[str] = []
            paras = paragraphs(pages, where["pages"], dropped)
            text = render(where, src, paras)
            if out.exists() and out.read_text() == text:
                continue
            bad += 1 if args.check else 0
            print(f"{key} {v['id']}: {'out of date' if args.check else 'saved'}, {len(text.splitlines())} lines")
            if not args.check:
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_text(text)
                print("  left out: " + ("; ".join(f"{x} ({n} times)" if n > 1 else x for x, n in Counter(map(_shape, dropped)).items()) or "nothing"))
    if args.check and not args.agency:
        for old in sorted(set((store.AB481 / FOLDER).glob("*/*.txt")) - wanted):
            print(f"{old.relative_to(store.AB481)}: no policy version points to it")
            bad += 1
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
