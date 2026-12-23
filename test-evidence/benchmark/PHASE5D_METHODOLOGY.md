# AccessLens Phase 5D Independent Evaluation Methodology

## 1. Objective

Phase 5D expands AccessLens AI's independent evaluation set to **32 unseen HTML fixtures** (**41 labelled detection checks**, **26 repair/refusal specifications**) across five targeted accessibility categories, measuring:

1. **Detection accuracy** (TP, FP, FN, TN, precision, recall, F1, Wilson 95% CI, per-category and per-rule breakdowns).
2. **Repair & refusal intelligence** (correct repairs, incorrect repairs, correct refusals with structured manual-review guidance, incorrect refusals, target resolution, unrelated markup preservation, new violations, and 3-repeat determinism).
3. **End-to-end Manual Review workflow integration** (Scan → Issue → Repair attempt → Refusal → `ManualReview` record → Reviewer assignment → Status transitions → Resolution → Closure, including persistence across reopened database sessions).

## 2. Dataset Independence & Ground-Truth Derivation

- **Fixtures directory**: `benchmark/phase5d_eval_fixtures/` (32 HTML files).
- **Dataset**: `benchmark/phase5d_eval_dataset.json`.
- **Manifest**: `benchmark/phase5d_eval_manifest.json` (records dataset SHA-256 and per-fixture SHA-256 hashes).
- **Independence**: Every fixture has a unique filename and SHA-256 digest with zero overlap against `benchmark/fixtures/`, `benchmark/interaction_fixtures/`, and `benchmark/phase4_eval_fixtures/`.
- **Ground truth**: Labels (`violation`, `pass`, `ambiguous`, `incomplete`) and repair expectations (`repair`, `refusal`) were authored from WCAG 2.1, HTML, and WAI-ARIA 1.2 specifications independently of axe-core and AccessLens AI output.
- **Uncertain buckets**: `ambiguous` (e.g., generic `aria-label="button"`) and `incomplete` (e.g., two conflicting orphan `<label>` elements before one input) are reported separately and never counted as confirmed passes or violations.
- **Human semantic review**: Pending; no external human semantic reviews are claimed.

## 3. Categories Covered (32 Fixtures)

| Category | Fixtures | Checks | Repair Specs | Focus |
|---|---:|---:|---:|---|
| A. Complex ARIA widgets | 7 | 11 | 7 | Tablists, comboboxes, dialogs, disallowed/invalid ARIA, required parent |
| B. Icon-only controls | 7 | 8 | 5 | Valid `aria-label`, missing evidence, `aria-describedby`, generic label, broken `aria-labelledby`, label-content mismatch |
| C. Multilingual accessibility | 6 | 8 | 4 | Missing `lang`, underscore tags (`en_GB`, `fr_FR`), valid `es`/`fr`/`de`, unrecoverable `12345` |
| D. Forms and validation | 6 | 6 | 4 | Orphan labels, placeholder-only, multiple labels, `aria-required` + `aria-describedby`, select naming, ambiguous labels |
| E. Structural accessibility | 6 | 8 | 6 | Valid landmarks, missing landmark region, skipped heading order, empty heading, nested interactive, `aria-hidden-focus`, positive `tabindex` |
| **Total** | **32** | **41** | **26** | |

## 4. Browser & Sandbox Protocol

- **Primary browser**: Installed Google Chrome (`C:\Program Files\Google\Chrome\Application\chrome.exe`, `159.0.8154.60`) via Playwright `channel="chrome"`.
- **Bundled Chromium**: Retained as default `BrowserManager(engine="chromium", channel=None)`.
- **Firefox**: Preserved in `test_phase4b.py`; restricted Windows terminal sandbox limitation remains documented (`159.0` launches cleanly outside the restricted terminal sandbox).
- **Security**: All evaluations run inside `app/scanner/sandbox.py` (`sanitize_document`, strict nonce CSP, `service_workers="block"`, `block_everything` request abort, no live URL navigation).
