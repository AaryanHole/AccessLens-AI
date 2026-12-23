# Blind Human Semantic Review — Protocol

Status: **process prepared, no completed human reviews yet.** No human validation is claimed. Automated semantic heuristics (`_semantic_acceptability` in `benchmark/phase4_comparison.py`) are kept separate and must not be presented as human judgement.

## Purpose

Evaluate whether generated repair patches are semantically useful and safe, separate from automated heuristics and rule checks:
- repair usefulness for the accessibility problem;
- accessible-name meaning (generic, misleading, duplicated, contextually wrong);
- preservation of unrelated markup;
- ARIA correctness;
- potential regressions.

## Blinding

`benchmark/semantic_review.py --build` creates:
- `blinded_packet.json` — the reviewer copy. It contains no pipeline name, no report path, no dataset directory path and no automated semantic score. Fixture paths are reduced to file names.
- `blinded_packet_key.json` — the coordinator key that maps each `HSR-###` item to its source pipeline(s), report and patch hash. Reviewers must not receive this key or the source comparison reports.
- `review_form.csv` — one blank row per item for each reviewer.
- `adjudication_sheet.csv` — blank sheet for disagreements.

Patches are deduplicated by case, rule, node and patch hash. If several pipelines generated the same patch, the item appears once and the key records all sources.

## Review procedure

1. Give the same `blinded_packet.json` and `review_form.csv` to two independent reviewers.
2. Each reviewer completes their own CSV file (for example `reviewer_a.csv` and `reviewer_b.csv`). Each file must contain one reviewer ID, one row per `item_id`, all five dimension judgements, an overall decision (`accept`, `reject`, `needs_changes`) and optional comments. Do not discuss items before both forms are complete.
3. Score the two files with:
   `python benchmark/semantic_review.py --score reviewer_a.csv reviewer_b.csv`
4. If reviewers disagree on an item, complete `adjudication_sheet.csv` with `item_id`, `final_decision`, `rationale` and `adjudicator_id`. Include the reviewer decisions if you want the scorer to cross-check them. Then run:
   `python benchmark/semantic_review.py --score reviewer_a.csv reviewer_b.csv --adjudication adjudication_sheet.csv`
5. The scorer rejects incomplete rows, invalid values, duplicate rows, extra reviewers, duplicate adjudications and adjudications for items without a disagreement. It never fills missing judgements or invents adjudication.

## Scoring

- Overall decision agreement and Cohen's kappa for binary `accept` vs not-accept on paired items. Kappa is reported as `n/a` with a note when the expected agreement is 1 (undefined).
- Per-dimension agreement for usefulness, accessible-name quality, preservation, ARIA correctness and regression risk.
- Disagreements are reported separately from adjudications: overall decision disagreements, dimension disagreements, item-level disagreements requiring adjudication, validated adjudications and still-unadjudicated items.
- A complete result requires exactly two distinct reviewer IDs, one valid row per reviewer per item, every packet item paired, and all disagreements adjudicated.

## Reproducible reports

- Default report files:
  - `benchmark/reports/phase5a-human-semantic-review-report.json`
  - `benchmark/reports/phase5a-human-semantic-review-report.md`
- The report is a deterministic function of the packet, supplied review CSV files, optional adjudication CSV and their SHA-256 hashes. It includes no wall-clock timestamp, so running the same inputs again gives identical output.
- The earlier `benchmark/reports/human-semantic-review-status.json` is kept unchanged as the Phase 4B report. Phase 5A reports are written to the new paths above.
- The report states clearly when human validation is not complete. Only a report with status `complete_paired_reviews` or `complete_adjudicated` (two independent reviewers completed every item and adjudication is complete) has `human_validation_complete: true`.

## Current status

- Packet last built from the Phase 4/4B comparison reports with blinded fixture file names.
- Completed human reviews: **0**. Human validation is pending a real external or internal reviewer.
- Current report status: `pending_no_completed_reviews`; no human validation is claimed.
