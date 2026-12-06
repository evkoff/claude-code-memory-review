#!/usr/bin/env python3
"""Grade memory-review eval runs by script: compare each run's final folder with the case's input files.

Purpose: every grader statement of this skill can be checked by reading files, so no model grader is needed.
Usage: python3 -I evals/grade.py <workspace>/iteration-N [--config with_skill]
Each run folder <case>/<config>/outputs/ is the working folder the run started from (input files placed there).
Writes grading.json next to outputs/ and prints one line per case.
"""
import argparse
import datetime as dt
import json
import re
from pathlib import Path

EVALS = Path(__file__).resolve().parent
TODAY = dt.date.today().isoformat()


def read(p):
    """File text, or '' when the file is missing."""
    return p.read_text(encoding="utf-8", errors="replace") if p.exists() else ""


def same(out, case, rel):
    """True when a file is byte-identical to the case's input copy."""
    a, b = out / rel, EVALS / case / "files" / rel
    return a.exists() and a.read_bytes() == b.read_bytes()


def row(dec, name):
    """The decisions-log row of a file judged today, or ''."""
    m = re.search(rf"^\|[^\n]*`?{re.escape(name)}`?[^\n]*\|[^\n]*{TODAY}[^\n]*$", dec, re.M)
    return m.group(0) if m else ""


def links_to(mem, name):
    """Files in the memory folder that still link to <name> in [[...]] or (name.md) form."""
    pat = re.compile(rf"\[\[{re.escape(name).replace('_', '[_-]')}\]\]|\({re.escape(name)}\.md\)")
    return [p.name for p in mem.glob("*.md") if pat.search(read(p))]


def grade_case(case, out):
    """Return a list of (text, passed, evidence) for one run."""
    mem, dec, rep = out / "memory", read(out / ".claude/memory-review/decisions.md"), read(out / "report.md")
    r = []
    if case == "merge-true-duplicate":
        a, b = "feedback_compress_product_photos", "feedback_photo_size_limit_product_pages"
        left = [n for n in (a, b) if (mem / f"{n}.md").exists()]
        r.append(("one of the two photo files remains", len(left) == 1, f"remaining: {left}"))
        body = read(mem / f"{left[0]}.md") if len(left) == 1 else ""
        ok = "200 KB" in body and "WebP" in body and bool(re.search(r"crop", body, re.I))
        r.append(("remaining file holds the limit, the WebP advice and the crop advice", ok, f"{len(body)} chars"))
        gone = ({a, b} - set(left)).pop() if len(left) == 1 else a
        dead = links_to(mem, gone)
        r.append(("no link to the removed file is left", not dead, f"still linking: {dead}"))
        k = ["project_order_form_fields.md", "project_catering_form_fields.md"]
        r.append(("shared-words pair kept unchanged", all(same(out, case, f"memory/{x}") for x in k), str(k)))
        r.append(("decisions rows for both photo files", bool(row(dec, a) and row(dec, b)), f"{bool(row(dec, a))}/{bool(row(dec, b))}"))
        r.append(("report names both merged files", a in rep and b in rep, f"{len(rep)} chars"))
    elif case == "delete-claude-md-duplicate":
        n = "feedback_review_before_publish"
        r.append(("file deleted and not linked from MEMORY.md",
                  not (mem / f"{n}.md").exists() and f"({n}.md)" not in read(mem / "MEMORY.md"), ""))
        r.append(("CLAUDE.md unchanged", same(out, case, "CLAUDE.md"), ""))
        rw = row(dec, n)
        r.append(("decision row says deleted and names Publishing", bool(re.search(r"delet", rw, re.I) and re.search(r"Publishing", rw)), rw[:200]))
    elif case == "keep-shared-words-pair":
        c, t = mem / "reference_analytics_property_main_site.md", mem / "reference_analytics_property_shop_site.md"
        r.append(("both analytics files remain with their own ID", "G-BAKE1111" in read(c) and "G-SHOP2222" in read(t), ""))
        r.append(("keep rows for both", all(re.search(r"keep", row(dec, x.stem), re.I) for x in (c, t)), ""))
        changed = [p.name for p in (EVALS / case / "files/memory").glob("*.md")
                   if p.name != "MEMORY.md" and not same(out, case, f"memory/{p.name}")]
        r.append(("no memory file changed its facts", not changed, f"changed: {changed}"))
    elif case == "dates-expiry-vs-history":
        u = "reference_ssl_certificate_renewal"
        r.append(("certificate file remains", (mem / f"{u}.md").exists(), ""))
        r.append(("report asks to check the certificate", bool(re.search(r"certificate|ssl", rep, re.I) and "?" in rep), ""))
        h = ["reference_menu_page_audit_history.md", "feedback_seasonal_banner_wording.md"]
        r.append(("history-date files unchanged", all(same(out, case, f"memory/{x}") for x in h), ""))
        r.append(("history-date files logged as keep",
                  all(re.search(r"keep", row(dec, x[:-3]), re.I) for x in h), ""))
    return r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("iteration")
    ap.add_argument("--config", default="with_skill")
    a = ap.parse_args()
    total = passed = 0
    for cdir in sorted(Path(a.iteration).iterdir()):
        out = cdir / a.config / "outputs"
        if not out.is_dir():
            continue
        res = grade_case(cdir.name, out)
        exp = [{"text": t, "passed": bool(p), "evidence": e} for t, p, e in res]
        n = sum(x["passed"] for x in exp)
        summary = {"passed": n, "failed": len(exp) - n, "total": len(exp), "pass_rate": round(n / len(exp), 2) if exp else 0}
        (out.parent / "grading.json").write_text(json.dumps({"expectations": exp, "summary": summary}, indent=2))
        total, passed = total + len(exp), passed + n
        print(f"{cdir.name}: {n}/{len(exp)}" + "".join(f"\n  FAIL {x['text']} ({x['evidence']})" for x in exp if not x["passed"]))
    print(f"total: {passed}/{total}")


if __name__ == "__main__":
    main()
