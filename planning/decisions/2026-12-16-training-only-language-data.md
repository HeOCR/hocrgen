# 2026-12-16: Training-only text may be used as language data (safeguard 1 lifted)

- **Status:** accepted
- **Decided by:** the maintainer (Shay Palachy Affek), 2026-12-16 ("Shay 2026-12-16 over-caution release"), relayed by heocr-lead.
- **Written by:** `heocr-data helper[claude/claude-code#shay-macbook-m4]@heocr/opensource`
- **Supersedes:** safeguard 1 of `2026-11-11-knesset-protocols-training-vs-release.md` ("No language data from training-only text"). That safeguard sits under "Safeguards for every training-only input", Part 2, lines 74-81 of that file. The 2026-11-11 file is left as it was decided.

## Decision

Training-only text may now be used as language data *in training*. This covers committee protocols from 1976 on, bill explanatory notes and un-enacted bill text, private members' bills, and the other sources of `2026-12-16-over-caution-release-training-only-sources.md`. "Language data" means word lists, dawgs, punctuation and number lists, n-gram and language models, and similar resources.

## What does not change

- **Training-only text is still never published.**
  - No line crop, page image or transcription of it enters a released dataset, glyph bank or benchmark.
  - A language resource built from it, such as a word list, dawg or n-gram list, is not shipped as a standalone or published artefact.
  - The `release_scope: training_only` flags, the source `release_scope` settings and the release guard (`refuse_training_only_release`) stay strict.
- **Safeguards 2-4 of the 2026-11-11 decision stay:**
  - single-line crops only;
  - exact-duplicate lines removed before training;
  - the blank-image probe before every weight release.
- **The privacy screens are unchanged:** the committee private-name gate and the court ruling screen.

## Enforcement

No hocrgen code or config flag enforced safeguard 1; it was a written rule only. This note updates the places that state it:

- `docs/knesset_lines_r9_report.md`, item 5 of its constraints: a dated note.
