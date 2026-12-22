#!/usr/bin/env python3
"""Back up the memory folder and build the candidate list for a memory review.

Purpose: Claude should read only the memory files that may need a decision,
not all of them. This script finds them without a model:
  1. pairs of similar files (merge candidates),
  2. files with a date or deadline in the past (stale facts),
  3. files close to a CLAUDE.md section (maybe already a project rule),
  4. index problems: files missing from MEMORY.md, links to missing files,
  5. the other changed files, for a quick look.
Before listing, it copies the memory folder to
<project>/.claude/memory-review/backups/<date>/memory/, so every edit of the review
has a "before" copy. On the first run it also creates the data folder
<project>/.claude/memory-review/ (decisions.md from templates/, lists/, backups/).
It writes a Markdown list and prints only the counts.

Usage (from the project folder; every path has a default):
  python3 -I <skill>/scripts/memory_review_list.py
  python3 -I <skill>/scripts/memory_review_list.py --project . --memory-dir memory --out list.md
  python3 -I <skill>/scripts/memory_review_list.py --self-test
"""
import argparse
import datetime as dt
import math
import os
import re
import shutil
import sys
import tempfile
from collections import Counter
from pathlib import Path

# Thresholds that worked in manual reviews:
# pairs at 0.35 and above held every real merge; 0.30-0.35 gave none.
PAIR = 0.35
RULE = 0.30

# Words that carry no topic: dropped before comparing texts.
STOP = set("""the a an and or of to in on for is are be was were it its this that with as at by from not no
never only when then than into via per she her we our you your do does did has have had will can
must should all any each one two new old use used also so if but more less who what which how why""".split())

MONTHS = {m: i + 1 for i, m in enumerate(
    "jan feb mar apr may jun jul aug sep oct nov dec".split())}

# A past date right after one of these words is a deadline, whatever the file date.
DEADLINE = re.compile(r"(?:until|expires?|expiry|stale after|valid to|check(?:ed)? (?:on|by|again)|recheck|"
                      r"re-check|due|deadline|revisit)\W{1,3}([^\n]{0,40})", re.I)


def default_memory_dir(project):
    """Claude Code's memory folder for a project: ~/.claude/projects/<path, non-alphanumerics as '-'>/memory.

    Why this key: Claude Code names the project folder after the working directory path,
    with every character that is not a letter or digit turned into '-'.
    """
    slug = re.sub(r"[^A-Za-z0-9]", "-", str(Path(project).resolve()))
    return Path.home() / ".claude" / "projects" / slug / "memory"


def parse(path):
    """Split a memory file into its frontmatter fields and its body."""
    text = path.read_text(encoding="utf-8", errors="replace")
    fm, body = {}, text
    m = re.match(r"^---\n(.*?)\n---\n?(.*)$", text, re.S)
    if m:
        body = m.group(2)
        for line in m.group(1).splitlines():
            k, _, v = line.strip().partition(":")
            if v:
                fm[k.strip()] = v.strip().strip('"')
    return fm, body


def words(text):
    """Topic words of a text: lower case, no stop words, no short tokens."""
    return [w for w in re.findall(r"[a-z0-9][a-z0-9_\-]+", text.lower())
            if w not in STOP and len(w) > 2]


def tfidf(docs):
    """Turn word lists into normalised TF-IDF vectors (dicts), for cosine similarity."""
    df = Counter(w for d in docs for w in set(d))
    n = len(docs)
    out = []
    for d in docs:
        tf = Counter(d)
        v = {w: c * math.log(n / df[w]) for w, c in tf.items() if df[w] < n}
        norm = math.sqrt(sum(x * x for x in v.values())) or 1
        out.append({w: x / norm for w, x in v.items()})
    return out


def cos(a, b):
    """Cosine similarity of two normalised sparse vectors."""
    if len(a) > len(b):
        a, b = b, a
    return sum(x * b.get(w, 0) for w, x in a.items())


def dates_in(text):
    """All calendar dates written in a text (ISO '2026-12-09' or '9 Dec 2026')."""
    found = [(int(y), int(mo), int(d)) for y, mo, d in re.findall(r"\b(20\d\d)-(\d\d)-(\d\d)\b", text)]
    for d, mo, y in re.findall(r"\b(\d{1,2}) ([A-Za-z]{3})[a-z]*\.? (20\d\d)\b", text):
        k = mo.lower()[:3]
        if k in MONTHS:
            found.append((int(y), MONTHS[k], int(d)))
    out = []
    for y, mo, d in found:
        try:
            out.append(dt.date(y, mo, d))
        except ValueError:
            pass
    return out


def modified(fm, path):
    """Last change date of a memory file: the later of frontmatter 'modified' and file time.

    Why both: merges and Bash edits change the file but not the 'modified' field.
    """
    ft = dt.date.fromtimestamp(path.stat().st_mtime)
    m = re.match(r"(\d{4}-\d\d-\d\d)", fm.get("modified", ""))
    return max(ft, dt.date.fromisoformat(m.group(1))) if m else ft


def claude_sections(project):
    """Sections of the project CLAUDE.md, as (heading, text) pairs; none when there is no CLAUDE.md."""
    f = Path(project) / "CLAUDE.md"
    if not f.exists():
        return []
    parts = re.split(r"^## ", f.read_text(encoding="utf-8"), flags=re.M)[1:]
    return [(p.splitlines()[0], p) for p in parts]


def read_judged(decisions):
    """File name -> date it was last judged, from the decisions log (rows '| `name` | date | ...')."""
    judged = {}
    if decisions.exists():
        for m in re.finditer(r"^\| *`?([\w\-]+)`? *\| *(\d{4}-\d\d-\d\d) *\|", decisions.read_text(), re.M):
            d = dt.date.fromisoformat(m.group(2))
            judged[m.group(1)] = max(d, judged.get(m.group(1), d))
    return judged


def backup(memory, data, today):
    """Copy the memory folder to <data>/backups/<today>/memory/ (memory-2, -3... if taken). Return the path."""
    base = Path(data) / "backups" / today.isoformat()
    dest, n = base / "memory", 2
    while dest.exists():
        dest, n = base / f"memory-{n}", n + 1
    shutil.copytree(memory, dest)
    return dest


def bootstrap(data):
    """Create the data folder on the first run: decisions.md from templates/, lists/, backups/, .gitignore.

    Why a .gitignore: backups and lists hold copies of private memory files, so they must stay out of git.
    Existing files are never overwritten.
    """
    data = Path(data)
    for sub in ("lists", "backups"):
        (data / sub).mkdir(parents=True, exist_ok=True)
    if not (data / "decisions.md").exists():
        shutil.copy(Path(__file__).resolve().parent.parent / "templates" / "decisions.md", data / "decisions.md")
    if not (data / ".gitignore").exists():
        (data / ".gitignore").write_text("backups/\nlists/\n")


def build(memory, project, decisions, since, pair_t, rule_t, today):
    """Find the candidates and return (markdown lines, counts dict)."""
    files = sorted(p for p in memory.glob("*.md") if p.name != "MEMORY.md")
    rows = []
    for p in files:
        fm, body = parse(p)
        rows.append(dict(path=p, name=p.stem, type=fm.get("type", "?"), desc=fm.get("description", ""),
                         body=body, mod=modified(fm, p), size=p.stat().st_size))

    # A file judged in an earlier review and unchanged since is not listed again.
    judged = read_judged(decisions)
    if since is None:
        # Default: everything changed since the last review (or the last 30 days, before the first one).
        since = max(judged.values(), default=today - dt.timedelta(days=30))
    fresh = [r for r in rows if r["mod"] >= since and judged.get(r["name"], dt.date.min) < r["mod"]]
    fresh_idx = {i for i, r in enumerate(rows) if r in fresh}

    # 1. Similar pairs among all files, where at least one side is fresh.
    sec = claude_sections(project)
    vecs = tfidf([words(r["name"].replace("_", " ") + " " + r["desc"] + " " + r["body"]) for r in rows]
                 + [words(t) for _, t in sec])
    mv, sv = vecs[:len(rows)], vecs[len(rows):]
    pairs = []
    for i in range(len(rows)):
        for j in range(i + 1, len(rows)):
            if i in fresh_idx or j in fresh_idx:
                s = cos(mv[i], mv[j])
                if s >= pair_t:
                    pairs.append((s, rows[i], rows[j]))
    pairs.sort(key=lambda x: -x[0])

    # 2. Dates or deadlines in the past: a date later than the file's last change and earlier than today,
    # or a past date right after a deadline word (a later edit elsewhere in the file hides the first rule).
    stale = []
    for r in rows:
        text = r["body"] + " " + r["desc"]
        due = {d for d in dates_in(text) if r["mod"] < d < today}
        for m in DEADLINE.finditer(text):
            due |= {d for d in dates_in(m.group(1)) if d < today}
        # A file judged on or after its last change was already decided for these dates:
        # only a date that passed after that review is new.
        j = judged.get(r["name"], dt.date.min)
        if j >= r["mod"]:
            due = {d for d in due if d > j}
        if due:
            due = sorted(due)
            # The lines around each past date, so the review reads a line, not the file.
            lines = [ln.strip() for ln in text.splitlines() if any(d in dates_in(ln) for d in due)]
            stale.append((r, due, lines[:3]))

    # 3. Fresh files close to a CLAUDE.md section.
    near_rule = []
    for i in fresh_idx:
        best = max(((cos(mv[i], v), h) for v, (h, _) in zip(sv, sec)), default=(0, ""))
        if best[0] >= rule_t:
            near_rule.append((best[0], rows[i], best[1]))
    near_rule.sort(key=lambda x: -x[0])

    # 4. Index checks. Index files (index_*.md) list topic files too: their links count as linked.
    idx = memory / "MEMORY.md"
    index = idx.read_text(encoding="utf-8") if idx.exists() else ""
    linked = set(re.findall(r"\(([\w\-]+\.md)\)", index))
    for p in files:
        if p.name.startswith("index_"):
            linked |= set(re.findall(r"\(([\w\-]+\.md)\)", p.read_text(encoding="utf-8")))
    names = {p.name for p in files}
    orphans = sorted(names - linked)
    dead = sorted(linked - names - {"MEMORY.md"})

    size = len(idx.read_bytes()) if idx.exists() else 0
    L = [f"# Memory review list: {today}", "",
         f"Files: {len(rows)}. Changed since {since} and not judged since: {len(fresh)}. MEMORY.md: {size} bytes.", "",
         f"## 1. Similar pairs (merge candidates), cosine >= {pair_t}: {len(pairs)}", "",
         "| Sim | File A | File B |", "|---|---|---|"]
    L += [f"| {s:.2f} | `{x['name']}` | `{y['name']}` |" for s, x, y in pairs]
    L += ["", f"## 2. Dates or deadlines in the past: {len(stale)}", "", "| File | Changed | Dates passed |", "|---|---|---|"]
    L += [f"| `{r['name']}` | {r['mod']} | {', '.join(map(str, d))} |" for r, d, _ in stale]
    L += ["", "Lines with the past dates:", ""]
    L += [f"- `{r['name']}`: " + " / ".join(ln[:300] for ln in lines) for r, _, lines in stale]
    L += ["", f"## 3. Close to a CLAUDE.md section, cosine >= {rule_t}: {len(near_rule)}", "",
          "| Sim | File | Section |", "|---|---|---|"]
    L += [f"| {s:.2f} | `{r['name']}` | {h} |" for s, r, h in near_rule]
    L += ["", f"## 4. Index: not linked {len(orphans)}, dead links {len(dead)}", ""]
    L += [f"- not linked: `{n}`" for n in orphans] + [f"- dead link: `{n}`" for n in dead]
    listed = {x["name"] for _, x, _ in pairs} | {y["name"] for _, _, y in pairs} \
        | {r["name"] for r, _, _ in stale} | {r["name"] for _, r, _ in near_rule}
    rest = sorted((r for r in fresh if r["name"] not in listed), key=lambda r: r["name"])
    L += ["", f"## 5. Changed files not in sections 1-3: {len(rest)}", "",
          "| File | Type | Changed | Bytes |", "|---|---|---|---|"]
    L += [f"| `{r['name']}` | {r['type']} | {r['mod']} | {r['size']} |" for r in rest]
    counts = dict(files=len(rows), fresh=len(fresh), pairs=len(pairs), stale=len(stale), near_rule=len(near_rule),
                  orphans=len(orphans), dead=len(dead), rest=len(rest))
    return L, counts, pairs, stale, near_rule, orphans, dead


def self_test():
    """Check the four detections on a small made-up memory folder. Prints 'self-test passed' or fails."""
    with tempfile.TemporaryDirectory() as t:
        proj = Path(t)
        mem = proj / "memory"
        mem.mkdir()
        (proj / "CLAUDE.md").write_text(
            "# Rules\n\n## Tokens\n\nTests run once per change, by whoever made the change, at the end of the edit. "
            "Never rerun tests an agent already ran.\n\n## Tickets\n\nNew tickets use issue type Story.\n")

        def mk(name, desc, body):
            (mem / f"{name}.md").write_text(f"---\nname: {name}\ndescription: \"{desc}\"\nmetadata:\n  type: feedback\n---\n\n{body}\n")
        mk("a_session_limit", "Warn the user when the session nears 200k tokens of context",
           "Warn at 200k tokens of context; compaction starts there; offer a new session and a handoff.")
        mk("b_session_compact", "Session context: compaction at 200k tokens, warn the user",
           "Compaction at 200k tokens of context; warn the user and offer a handoff and a new session.")
        mk("c_tests_once", "Tests run once per change", "Tests run once per change, by whoever made the change. Never rerun tests an agent already ran.")
        mk("d_export", "Analytics export", "**Expiry: 2025-01-31.** Ask for a fresh export after this date.")
        mk("e_unlinked", "Gardening", "Roses need sun.")
        (mem / "MEMORY.md").write_text("- [A](a_session_limit.md)\n- [B](b_session_compact.md)\n- [C](c_tests_once.md)\n"
                                       "- [D](d_export.md)\n- [Gone](gone_file.md)\n")
        dec = proj / "decisions.md"
        L, c, pairs, stale, near, orphans, dead = build(mem, proj, dec, dt.date(2000, 1, 1), PAIR, RULE, dt.date.today())
        pair_names = {frozenset((x["name"], y["name"])) for _, x, y in pairs}
        assert frozenset(("a_session_limit", "b_session_compact")) in pair_names, f"pair missed: {pair_names}"
        assert any(r["name"] == "d_export" for r, _, _ in stale), "past deadline missed"
        assert any(r["name"] == "c_tests_once" for _, r, _ in near), "CLAUDE.md duplicate missed"
        assert orphans == ["e_unlinked.md"] and dead == ["gone_file.md"], f"index: {orphans} {dead}"
        # A judged, unchanged file drops out of the fresh set.
        # A file with a past deadline, judged after its last change, does not come back in the past-date section.
        dec.write_text(f"| `e_unlinked` | {dt.date.today()} | keep |\n| `d_export` | {dt.date.today()} | flag |\n")
        _, c2, _, stale2, *_ = build(mem, proj, dec, dt.date(2000, 1, 1), PAIR, RULE, dt.date.today())
        assert c2["fresh"] == c["fresh"] - 2, f"judged file not skipped: {c2['fresh']} vs {c['fresh']}"
        assert not any(r["name"] == "d_export" for r, _, _ in stale2), "judged file with past date listed again"
        # Backup goes to backups/<date>/memory, then memory-2.
        data = proj / ".claude/memory-review"
        b1, b2 = backup(mem, data, dt.date.today()), backup(mem, data, dt.date.today())
        assert b1.name == "memory" and b2.name == "memory-2" and (b2 / "MEMORY.md").exists()
        assert b1.parent.parent.name == "backups", b1
        # First run: the data folder is created from the templates.
        d2 = proj / "fresh" / ".claude/memory-review"
        bootstrap(d2)
        assert (d2 / "decisions.md").exists() and (d2 / "lists").is_dir() and (d2 / ".gitignore").exists()
        # A key like Claude Code's: every non-alphanumeric character becomes '-'.
        assert default_memory_dir("/a/b c/d_e").parent.name == "-a-b-c-d-e", default_memory_dir("/a/b c/d_e")
    print("self-test passed")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--project", default=os.environ.get("CLAUDE_PROJECT_DIR", "."), help="project folder (CLAUDE.md, .claude/memory-review/)")
    ap.add_argument("--memory-dir", help="memory folder; default: Claude Code's memory folder of the project")
    ap.add_argument("--decisions", help="decisions log; default: <project>/.claude/memory-review/decisions.md")
    ap.add_argument("--out", help="list file; default: <project>/.claude/memory-review/lists/<date>-list.md")
    ap.add_argument("--since", help="list files changed on or after this date; default: the last review date")
    ap.add_argument("--pair", type=float, default=PAIR, help="similarity threshold for merge pairs")
    ap.add_argument("--rule", type=float, default=RULE, help="similarity threshold to a CLAUDE.md section")
    ap.add_argument("--no-backup", action="store_true", help="skip the backup copy (only for a dry look)")
    ap.add_argument("--self-test", action="store_true", help="run the built-in checks and exit")
    a = ap.parse_args()
    if a.self_test:
        self_test()
        return
    today = dt.date.today()
    project = Path(a.project).resolve()
    memory = Path(a.memory_dir).resolve() if a.memory_dir else default_memory_dir(project)
    if not memory.is_dir():
        sys.exit(f"memory folder not found: {memory}")
    data = project / ".claude/memory-review"
    bootstrap(data)
    decisions = Path(a.decisions) if a.decisions else data / "decisions.md"
    out = Path(a.out) if a.out else data / f"lists/{today}-list.md"
    since = dt.date.fromisoformat(a.since) if a.since else None
    bdir = None if a.no_backup else backup(memory, data, today)
    L, c, *_ = build(memory, project, decisions, since, a.pair, a.rule, today)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(L) + "\n", encoding="utf-8")
    print(" ".join(f"{k}={v}" for k, v in c.items()))
    print(f"list: {out}")
    print(f"backup: {bdir}" if bdir else "backup: skipped")


if __name__ == "__main__":
    main()
