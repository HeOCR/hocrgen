# 2026-12-16: Over-caution release: four training-only sources

- **Status:** accepted
- **Decided by:** the maintainer (Shay Palachy Affek), 2026-12-16 ("Shay 2026-12-16 over-caution release"), relayed by heocr-lead. He released TRAIN exclusions that a data audit found over-cautious or contradicted by his earlier decisions.
- **Written by:** `heocr-data helper[claude/claude-code#shay-macbook-m4]@heocr/opensource`
- **Planning notation:** `F8h` (parent milestone F8; plan source `planning/tasks/f8-real-source-map.md`).
- **Builds on:**
  - `2026-11-10-legal-strategy.md`: a faithful scan of a public-domain book carries no new right.
  - `2026-11-11-knesset-protocols-training-vs-release.md`: committee protocols, training on all periods (Part 1), and bills, training on all periods (Part 2: "Training is allowed on every bill").
  - `2026-11-11-court-rulings-scope.md`: the privacy scope of court rulings, which stays.
- **Supersedes:**
  - The Reshumot rule that ילקוט הפרסומים, bills and the other non-section-6 series "are never admitted" (F8e, `src/hocrgen/data/reshumot/snapshot/snapshot.yaml`), for ילקוט הפרסומים and bills only.
  - The fetcher gate `post_1975_committee_protocol_pending_legal_opinion`. The 2026-11-11 decision already replaced F8 decision 5, but the gate was never changed.
  - The "courts left out for now" ruling (option (c)) of `2026-11-11-court-rulings-scope.md`, for training only.
  - The F8d exclusion of the two HUC Klau Library YidTakNL prints for the photographer's notice.

## Decision

Four sources are admitted to TRAIN as **training only**. Their pages, crops and text feed training lists and Apache-2.0 weights. None of them enters a published dataset, glyph bank, benchmark or any other released artefact.

| Source id | Fetcher | What | Basis |
|---|---|---|---|
| `reshumot_training_only` | `reshumot` | ילקוט הפרסומים (gazette FolderType 2) and bills: הצעות חוק - הממשלה (6) and הצעות חוק כנסת וממשלה (8), born-digital era (2005 on). Series 8 ends about 2002 (BookletYear 70), so it has no born-digital booklet today. | Shay 2026-12-16; Shay 2026-11-11, bills: training on all periods |
| `knesset_committee_protocols_1976on` | `knesset_committee` | committee protocol scans of sessions from 1976-01-01 on | 2026-11-11 decision, item 1 |
| `supreme_court_rulings` | `court_rulings` | Supreme Court judgments, behind the screen below | Shay 2026-12-16; section 6 |
| `yidtaknl_huc_klau` | `yidtaknl` | HUC Klau Library RBR O 128 (1711) and RBR D 129 (1765), 41 pages | Shay 2026-12-16; 2026-11-10 rule on faithful scans |

## How it is applied

1. **One flag, three places.**
   - The source's `settings.extra.release_scope: training_only`.
   - Its contract entry's `training_only: true` (`real_source_contract.yaml`). A training-only entry is `not_promoted`, has no floor and counts toward no floor.
   - `hocrgen.privacy.training_only.TRAINING_ONLY_SOURCE_IDS`.

   `hocrgen config validate` fails when the three disagree, when a training-only source is default-public, or when a profile that publishes includes one.
2. **Every candidate is marked.** Each candidate of a training-only source carries `release_scope: training_only`, `training_only: true` and `never_publish: true`.
3. **The release export refuses it.** `refuse_training_only_release` stops the export on any such row, and on any row of a `TRAINING_ONLY_SOURCE_IDS` source, whatever the row claims.
4. **No page is in two sources.**
   - The public Reshumot source never admits FolderType 2, 6 or 8 (`series_training_only`), and the training-only one never admits 1 or 3 (`section_6_series_in_training_only_source`).
   - The public committee source never admits a session after 1975-12-31 (`post_1975_committee_protocol_training_only`), and the training-only one never admits an earlier session (`pre_1976_committee_protocol_publishable`).
   - The public YidTakNL source still requires an open NLI scan licence, so it never takes the HUC prints. The HUC source admits only those two records, recorded with `training_rights_basis: faithful_reproduction_of_public_domain_work`.
5. **Court screen** (`hocrgen.privacy.court_rulings`, `court_rulings_screen.v2`). It runs per ruling before any page becomes a candidate, and it fails closed.
   - **The 2026-11-11 scope stays:** judgments only, and only the case types עע"מ, ע"א and בג"ץ.
   - **A whole ruling is dropped** for any of these:
     - publication-ban wording in its metadata or on any page (חסוי, אסור בפרסום, איסור פרסום, נאסר פרסום, בדלתיים סגורות, and "פורסם בהיתר" / "הותר לפרסום" variants);
     - an anonymised party (פלוני, אלמוני, and their feminine and plural forms);
     - a page with empty or whitespace-only text; rows that repeat a page index or disagree on the ruling metadata; no party metadata and no parties parseable from the case name (v2, after review on #215);
     - a party named by initials only;
     - a protected category: family or adoption matters, sexual offences, minors' proceedings, mental health.
   - **A single page is dropped** when it names a minor (קטין and its forms, a child by role, or an age under 18).
6. **Never published, and the 2026-11-11 Part 2 safeguards still apply:**
   - single-line crops only;
   - exact-duplicate lines removed;
   - the blank-image probe before every weight release.

   The language-data safeguard is lifted separately by `2026-12-16-training-only-language-data.md`.

## Still out

- The other Reshumot series (קובץ התקנות שיעורי מכס, אמנות and the rest).
- Reshumot booklets before the born-digital era.
- Court interim decisions, orders and summaries, and all criminal, family and other case types outside the 2026-11-11 scope.

## Route notes (2026-12-16)

- **Gazette and Knesset APIs:** as before. F8 decision 4, throttled, with no nested `$expand`/`$select` on the Knesset OData.
- **Courts: no compliant fetch route today.**
  - On 2026-12-16, a single throttled `robots.txt` request to `supremedecisions.court.gov.il` got the site's bot-detector page ("חסימת בקשה לא מורשת"). The site's terms also bar automated requests. Nothing was fetched, and the block is not to be worked around.
  - The Hugging Face snapshot (`LevMuchnik/SupremeCourtOfIsrael`) still has an unstated licence. Its metadata counts 84,339 judgments (60,809 non-technical) of 751,194 documents, crawled in 2022.
  - So the source and its screen are ready, but its snapshot stays empty until the maintainer chooses a route: option (a) or (b) of the 2026-11-11 court decision.
