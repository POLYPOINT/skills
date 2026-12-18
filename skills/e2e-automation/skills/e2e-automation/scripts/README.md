# Scripts

Four helpers in plain Python 3 (3.9 or newer, standard library only). Each has
`--help` and `--selftest`. Example data is in `../assets/*.example.*`.

| Script                 | What it is for                                                                                                                                                                                 | When the skill calls it                                                                                                                               |
| ---------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------- |
| `check_cases.py`       | The coverage contract. Checks case batch files against the scenario catalogue, the suite tree and the format rules. Nothing is written to the test-management tool while it fails              | Phase 3: after writing each batch (default mode), after the tool returned the ids (`--written`), and once over all batches for the audit (`--global`) |
| `scan_staged.py`       | Scans the staged git diff for secret values, token shapes, secret-like file names and symlinks. Prints key names and line numbers, never a value                                               | Before every commit to the E2E root or the harness                                                                                                    |
| `failure_signature.py` | Gives every red a signature and labels it against the previous run: NEW, SAME (with a streak), CHANGED, KNOWN. A regression is a NEW failure; skipped cases are not reds and are counted apart | Phase 8: after every run, before triage; in the pipeline's report stage                                                                               |
| `date_rules.py`        | The reference resolver for run-day-relative date rules (`D+1`, `W+1.tue`, `M+1.last`); checks rule files for invalid days, weekends and window limits                                          | Phase 6: when seeds or cases get dates; to cross-check the harness's own resolver                                                                     |

Exit codes: 0 = fine, 1 = findings, 2 = usage or unreadable input;
`failure_signature.py` also exits 3 with `--fail-on-regression` when there are regressions.

## Examples

```sh
# Coverage contract for one batch, before writing to the tool
python3 scripts/check_cases.py --config assets/checker.example.json assets/case-batch.example.json

# Secret scan before a commit (run inside the repository)
python3 scripts/scan_staged.py --secrets-file ~/.config/my-e2e/secrets.env --allow 'Bearer fake-'

# Label this run's reds against the last run
python3 scripts/failure_signature.py runs/today/results.json --previous runs/last/labelled.json \
    --known KNOWN-REDS.tsv --mask 'run-[0-9]+-[a-z]+' --out-dir runs/today/labels

# Resolve date rules for a run day; check a rule file over a year of run days
python3 scripts/date_rules.py --run-day 2027-02-03 D+1 W+1.tue M+1.last
python3 scripts/date_rules.py --run-day 2027-02-03 --check seed-rules.txt --window 30:90 --span 365
```
