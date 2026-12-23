# Three-Pipeline Comparison Report

## Phase 3C: Repair Quality and Reliability Engine

**Dataset hash:** `5128b2fb06cbef9d4d7b86f06215f810235d15a437a78cc97c79e1d64e65711d`
**Fixtures hash:** `de63b9c7318a42a9ff8130592ffb4b90383fe31bfa6ed01ade7a726d671bfbf3`

## Pipelines Compared

| Pipeline | Description |
|-----------|-------------|
| Original | NullProvider without enriched context |
| Context-Aware | NullProvider with enriched context (Phase 3B) |
| Phase 3C | NullProvider with strategy engine (Phase 3C) |

## Patch Generation Rate

| Pipeline | Patches Generated | Total Cases | Rate |
|-----------|-------------------|-------------|------|
| original | 8 | 30 | 8/30 (26.7%) |
| context_aware | 7 | 30 | 7/30 (23.3%) |
| phase3c | 7 | 30 | 7/30 (23.3%) |

## Patch Equivalence

- **Original vs Context-Aware identical:** `1`
- **Original vs Phase 3C identical:** `0`

## Patch Uniqueness

| Pipeline | Unique Patches / Total | Uniqueness Score |
|-----------|------------------------|------------------|
| original | 1.0000 | 1.0000 |
| context_aware | 0.8571 | 0.8571 |
| phase3c | 0.8571 | 0.8571 |

## Key Observations

Phase 3C uses the same underlying repair logic as the context-aware pipeline
but adds evidence-based strategy selection. The strategy engine:

- Uses enriched context to evaluate repair strategies
- Prefers minimal semantic corrections
- Refuses unsafe or ambiguous corrections
- Explains why a strategy was selected
- Identifies missing evidence

## Notes

- **Gemini evaluation: PENDING** - No API key configured. Live-provider evaluation requires a valid Gemini API key.
- **Baselines immutable:** Historical results are preserved; this comparison uses the same dataset and fixtures.
- **Repeatability:** Not measured here; see `repeatability.json` for separate repeatability data.
- **No fabricated improvements:** All numbers are from actual runs.
