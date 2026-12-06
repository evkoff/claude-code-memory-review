---
name: memory-review
description: Weekly review of Claude Code's auto-memory folder for one project. A script backs up the folder and lists only the files that may need a decision (similar pairs, dates or deadlines in the past, files that repeat a CLAUDE.md rule, index errors in MEMORY.md). Claude then decides per file to keep, merge, trim, move to a skill or CLAUDE.md, or delete, applies memory edits after the user's yes, logs every decision so the next review skips it, and reports in the user's language. Use when the user says "review my memory", "clean up memory", "MEMORY.md is too long", "deduplicate memories", "tidy my memory files", or when a reminder offers the weekly review. Not for saving one new fact (write that memory file directly).
---

# Memory review

Memory grows by one file per correction. Without a review, rules repeat, old facts outlive their date, and MEMORY.md (the index loaded into every session) costs attention in every turn.

The review spends model tokens only on files that may need a decision. A script finds them without a model. Claude reads only those, and reads them briefly.

`<skill>` is the folder that holds this SKILL.md. Paths below are relative to the project folder. The data folder is `.claude/memory-review/`: `decisions.md`, `lists/`, `backups/`. The script creates it on the first run from `<skill>/templates/`. The memory folder is `~/.claude/projects/<project-key>/memory/`: the script derives the key from the project path the way Claude Code does. Use `--memory-dir` to point at another folder.

## When to run

- Weekly, or when MEMORY.md grows long (over about 14 KB, or when Claude starts missing facts it should know).
- Not for one new fact: write that memory file directly.

Optional, for the user to add by hand (the skill never installs it): a SessionStart hook in `~/.claude/settings.json` that prints a reminder once a week. A small example:

```json
{
  "hooks": {
    "SessionStart": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "f=.claude/memory-review/last-reminder; if [ -z \"$(find \"$f\" -mtime -7 2>/dev/null)\" ]; then mkdir -p .claude/memory-review && touch \"$f\" && echo 'Weekly memory review is due: ask Claude to review memory.'; fi"
          }
        ]
      }
    ]
  }
}
```

## 1. Make the list

```bash
python3 -I <skill>/scripts/memory_review_list.py
```

- It copies the memory folder to `.claude/memory-review/backups/<today>/memory/` (or `memory-2`, `memory-3` when taken). This is the "before" copy of every edit in the review; do not make another.
- It writes the list to `.claude/memory-review/lists/<today>-list.md` and prints only the counts.
- It lists files changed since the last review that are not in the decisions log with a date on or after their last change.
- Defaults that worked: pairs at cosine >= 0.35, CLAUDE.md sections at >= 0.30. Keep them unless the user asks.
- Other options: `--project`, `--memory-dir`, `--decisions`, `--out`, `--since` (see `--help`).

If every section is empty, say so in one line and stop: nothing to decide.

## 2. Read the candidates

Read the list file, then only the files it names in sections 1-4.

- First read each file's description and first ~450 characters (`head -c 450`). Most decisions need no more. Read a whole file only to merge it or trim it.
- Section 5 (other changed files) is for a quick look at names and sizes. Open one only when its name or size suggests a problem (a file over ~6 KB often holds history). Log every section 5 file too ("keep: name and size only"), or it comes back next week.
- For section 3, read the CLAUDE.md section it names, so the comparison is with the rule as written now.

Reading files briefly costs about a sixth of reading them whole, and the decisions are the same.

## 3. Decide each file

Similarity in the list is only shared words. Two files about the same tool often share words and hold different rules.

Decide by each file's **main point**: the one rule or fact its description line states. Compare main points, not shared facts:

- Same main point: merge.
- The main point of one file is only one point inside the other: merge the narrower file into the wider one.
- Different main points, even with a shared fact or links to each other (a rule file and a reference file about the same system): keep both. A fact may stand in two files when each needs it for its own point.

| Decision | When | What to do |
|---|---|---|
| keep | The file has its own main point; similarity is only shared words or a shared fact; or a past date is a dated event (history: "checked on 3 Mar 2026", "until 11 June the form sent X") | Nothing. Log it with the reason. |
| merge into `<target>` | Same main point, or one file's main point is a point inside the other | Target: the wider file (its main point covers the other's); on a tie, the one with the richer **Why**. Fold in the lines only the other file has. Delete the other file. Redirect links (step 4). |
| trim | A rule file carries a long history (old states, earlier choices) | Keep the rules and their reasons. Move the history to `.claude/memory-review/history/<topic>-history-<date>.md`, link it from the file. |
| delete | The file repeats a project CLAUDE.md rule and adds nothing to it | Delete. Redirect links to the CLAUDE.md section or drop them. If the file adds something CLAUDE.md lacks (an exception, a system, a date), keep it. A line that only follows from the CLAUDE.md rule adds nothing. |
| flag: past date | A date or deadline in the file is in the past and the fact may be stale: an expiry line, a "recheck by" date, a plan date that passed | Do not delete or edit the facts. Ask the user in the report to check or refresh it; the file stays until a fresh fact replaces it. |
| propose: move to skill / CLAUDE.md | The fact is used by one skill only, or it is a rule for every task | Show the exact edit and wait for the user's yes. Do not edit the skill or CLAUDE.md in the review before that. |
| fix index | A file is missing from MEMORY.md or an index file, or a link points to a missing file | Add the one-line pointer, or fix or drop the link. |

When in doubt between merge and keep, keep: a wrong merge loses a rule, a missed merge only costs a few lines.

## 4. Apply the memory edits

Memory files are the only files edited in the review. Make each edit only after the user's yes: show the list of planned merges, trims, deletes and index fixes in one block, and wait. The backup from step 1 is the "before" copy.

- Never delete a memory file without the user's yes.
- After a merge or delete, search the memory folder for the removed name in both link forms: `[[name]]` (with `_` or `-`) and `(name.md)`. Point each to the target, or remove it from MEMORY.md.
- Keep MEMORY.md one line per entry, under ~14 KB.
- Never edit the backup folder.

## 5. Record the decisions

Add a section at the end of `.claude/memory-review/decisions.md`:

```markdown
## Review <D Mon YYYY>

Candidates: <n> (<which sections>). Result: <files before> -> <after>; MEMORY.md <KB before> -> <after>.

| File | Judged | Decision |
|---|---|---|
| `<name without .md>` | <YYYY-MM-DD> | <keep: reason / merged into X / merge target / deleted: same as CLAUDE.md, <section> / trimmed: ... / flag: deadline <date> passed / index fixed> |
```

- One row for every file judged, including keeps, merge targets and section 5 files. The script skips a file judged on or after its last change, so a missing row means the file comes back next week.
- Under "For the next review" at the top, keep only notes that change how the next review runs (a threshold, a section that gives only noise). Rewrite it; it is not a changelog.

## 6. Report

Reply in the user's language, short:

1. One sentence: files before -> after, MEMORY.md size before -> after.
2. What changed, one line per file: merged, deleted, trimmed, moved. Name the file.
3. Questions, each in four parts: the situation, the question ending with "?", the options with what follows from each, your recommendation and its reason. Typical ones: a past date to check, an edit to CLAUDE.md or a skill (with the exact text).
4. One line: where the decisions are recorded and where the backup is.

## Rules

- Back up before any edit. Do not rerun the script in the same review: the counts in its output are the counts.
- Edit only inside the memory folder, the data folder `.claude/memory-review/`. CLAUDE.md and skills change only after the user's yes, shown as the exact edit.
- Never delete a memory file without the user's yes.
- Backups and lists hold private memory text. The script adds a `.gitignore` in the data folder for them; do not commit them.
- No checker agents for a review: the user reads the report, and the backup undoes any edit.
