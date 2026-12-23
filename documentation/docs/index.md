# AccessLens AI Phase 2 — Deliverables Index

- `README_PHASE2.md` — top-level Phase 2 summary.
- `IMPLEMENTATION_REPORT.md` — detailed implementation report with real results and unresolved limitations.
- `IMPLEMENTATION_SUMMARY.md` — short implementation summary.
- `benchmark/ARCHITECTURE_PROPOSAL.md` — architecture proposal.
- `benchmark/UNLABELLED_FINDINGS_CLASSIFICATION.md` — classification of the original 38 unlabelled findings.
- `benchmark/REVIEW_LOG.md` — updated review and stage-status record.
- `docs/phase2_architecture_proposal.md`
- `docs/phase2_unlabelled_findings_classification.md`
- `docs/phase2_implementation_report.md`
- `docs/phase2_implementation_summary.md`
- `docs/phase2_next_steps.md`
- `backend/app/scanner/interaction.py` — Playwright interaction rule metadata and unified finding helpers.
- `backend/app/scanner/interaction_pipeline.py` — Playwright probes, axe dedupe, issue drafts and isolated runner.
- `backend/tests/test_interaction.py` — Tests for all interaction rules and live wiring.

Current fresh-run figures are in `IMPLEMENTATION_REPORT.md`, `IMPLEMENTATION_SUMMARY.md`, and `benchmark/reports/summary.md`; mirrored report copies in `docs/` match the root reports. Fresh run at 2026-12-16T08:18:59.843745+00:00: interaction checks ran on all 48 cases; 0 confirmed interaction findings, 8 manual-review findings, 1 axe duplicate suppressed, 0 axe-duplicate findings emitted.

Phase 2B interaction fixture benchmark at 2026-12-16T13:11:14.337157+00:00: 30 independent fixtures evaluated in Chromium and Firefox (2 repeats each); overall TP 9, FP 0, FN 0, TN 22; precision 1.000, recall 1.000, F1 1.000; macro precision 1.000, recall 1.000, F1 1.000; no browser differences on findings or check outcomes; repeatability 30/30 in each browser. Interaction confirmed findings are not counted as axe false positives.

Artefacts are mirrored in `docs/` for readability and in `benchmark/` for the working benchmark tree.
