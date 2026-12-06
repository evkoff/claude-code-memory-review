# claude-code-memory-review

A Claude Code skill that reviews the auto-memory folder of one project, once a week. A script backs up the folder and lists only the files that may need a decision. Claude then decides per file: keep, merge, trim, move or delete.

The script finds the candidates without a model: similar pairs, dates or deadlines in the past, files that repeat a rule from CLAUDE.md, and index errors in MEMORY.md (a missing line, a dead link, a file the index does not list). Claude reads only those files.

## What the list and a decision look like

This is an invented example of the list the script writes.

```markdown
# Memory review list: 2026-12-06

Files: 10. Changed since 2026-11-06 and not judged since: 10. MEMORY.md: 832 bytes.

## 1. Similar pairs (merge candidates), cosine >= 0.35: 1

| Sim | File A | File B |
|---|---|---|
| 0.75 | `feedback_compress_product_photos` | `feedback_photo_size_limit_product_pages` |

## 2. Dates or deadlines in the past: 1

| File | Changed | Dates passed |
|---|---|---|
| `reference_ssl_certificate_renewal` | 2026-12-06 | 2026-03-31 |
```

This is one decision line, as Claude logs it in `decisions.md`.

```markdown
| `feedback_photo_size_limit_product_pages` | 2026-12-06 | merged into feedback_compress_product_photos |
```

A file with a row in the log is skipped by the next review, until it changes.

## Install

As a plugin, inside Claude Code:

```
/plugin marketplace add evkoff/claude-code-memory-review
/plugin install memory-review@memory-review
```

Or copy the skill folder:

```
git clone https://github.com/evkoff/claude-code-memory-review
cp -r claude-code-memory-review/skills/memory-review ~/.claude/skills/
```

The script needs Python 3 and uses only the standard library.

## First run

Open Claude Code in your project and say "review my memory", "clean up memory" or "MEMORY.md is too long".

Claude Code keeps the memory of a project in `~/.claude/projects/<project-key>/memory/`. The script derives the key from the project path, the way Claude Code does. To use another folder, pass `--memory-dir`.

On the first run the script creates `.claude/memory-review/` in your project:

| Path | Holds |
|---|---|
| `decisions.md` | one row per judged file, from `templates/decisions.md` |
| `backups/<date>/memory/` | a copy of the memory folder, made before any edit |
| `lists/<date>-list.md` | the list of the run |
| `.gitignore` | keeps `backups/` and `lists/` out of git, because they copy your private memory |

## When to run

Weekly, or when MEMORY.md grows long. `SKILL.md` has a small example of a SessionStart hook that reminds you once a week. The skill never installs it. You add it yourself.

## What it never does

- It never edits a file outside the memory folder and `.claude/memory-review/`. CLAUDE.md and skills change only after your yes, shown as the exact edit.
- It never deletes or merges a memory file without your yes, and it always makes a backup first.
- It never reruns the script inside one review, and it never edits the backup.

## Tests

```
python3 -I skills/memory-review/scripts/memory_review_list.py --self-test
```

Four eval cases are in `skills/memory-review/evals/`: a true duplicate to merge, a copy of a CLAUDE.md rule to delete, a pair that only shares words, and past dates that are history or a real deadline. After a run, `python3 -I skills/memory-review/evals/grade.py <workspace>/iteration-N` checks the files.

## License

MIT
