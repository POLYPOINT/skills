#!/usr/bin/env python3
"""Label the reds of a run against the previous run, by failure signature.

A red that was green last time is a regression and needs attention today. A red
that fails exactly as before is already being handled. A red that fails in a new
way is news even though the case was red before. A known product red stays
linked to its ticket and raises nothing new. This script tells these apart.

Input: results files as JSON lists, one entry per case:
  {"case": "EC-03.1", "outcome": "failed", "step": "Then ...", "error": "...", "locator": "..."}
  outcome is one of passed, failed, env, blocked, skipped; locator is optional.
The previous file may be a plain results file or the JSON this script wrote
for that run (then streaks carry on).

A red is a case with outcome failed, env or blocked. Passed and skipped cases
are not reds: they get no signature and no label (streak 0), and skipped cases
are counted on their own in the summary.

Signature of a red: a stable hash of the outcome and the normalised
text "step | first error line | locator". Normalising removes what changes
from run to run without changing the failure: names matched by --mask, UUIDs,
absolute paths, dates and times, durations, ids and long digit runs, any other
number, and quoted source-code frames and stack lines in the error.

Labels (reds only):
  KNOWN    the case is in the --known file and its pattern (if any) matches
           the normalised text; wins over the others
  NEW      passed, skipped or absent in the previous run, or there is no
           previous run
  SAME     same signature as in the previous run; the streak counts the runs
  CHANGED  another signature than in the previous run; shows was / now
A regression is a NEW case with outcome failed.

--known FILE is a TSV with the columns case, ticket, pattern (pattern is an
optional regex searched in the normalised text, case-insensitive). Lines
starting with # and a header line starting with "case" are skipped.

Output (in --out-dir): labels.tsv, summary.md (counts per label and outcome,
the skipped count, regressions first) and labelled.json (pass it as --previous
next time).

Usage:
  failure_signature.py runs/current.json --previous runs/last/labelled.json \\
      --known KNOWN-REDS.tsv --mask 'clone-[a-z0-9]+' --out-dir runs/current-labels
  failure_signature.py --selftest

Exit codes: 0 done, 2 usage or input error, 3 regressions found and
--fail-on-regression was given.
"""
import argparse
import hashlib
import json
import os
import re
import sys

OUTCOMES = ("passed", "failed", "env", "blocked", "skipped")
NOT_RED = ("passed", "skipped")
LABELS = ("NEW", "CHANGED", "SAME", "KNOWN")
FRAME_LINE = re.compile(r"^\s*(>?\s*\d+\s*\||\|\s*\^|at\s)")
NORMALISE = [  # order matters: specific shapes first, bare numbers last
    (re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"), "<uuid>"),
    (re.compile(r"(?<![\w:/.])(?:[A-Za-z]:)?[\\/](?:[\w.-]+[\\/])*[\w.-]+(?::\d+)*"), "<path>"),
    (re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?\b"), "<address>"),
    (re.compile(r"\b\d{4}-\d{2}-\d{2}(?:[T ]\d{1,2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?)?\b"), "<date>"),
    (re.compile(r"\b\d{1,2}\.\d{1,2}\.\d{2,4}\b"), "<date>"),
    (re.compile(r"\b\d{1,2}:\d{2}(?::\d{2})?\b"), "<time>"),
    (re.compile(r"\b\d+(?:\.\d+)?\s?(?:ms|s|sec|seconds?|min|minutes?|h|hours?)\b"), "<duration>"),
    (re.compile(r"\b(?=[0-9a-fA-F]*\d)(?=[0-9a-fA-F]*[a-fA-F])[0-9a-fA-F]{8,}\b"), "<hex>"),
    (re.compile(r"\b(?=[\w-]*[A-Za-z])(?=(?:[\w-]*?\d){3})[\w-]+\b"), "<id>"),
    (re.compile(r"\b\d+(?:\.\d+)?\b"), "<n>"),
    (re.compile(r"\s+"), " "),
]


class InputError(Exception):
    """A results or known-reds file that cannot be used."""


# ---------------------------------------------------------------- signatures

def first_error_line(error):
    for line in (error or "").splitlines():
        if line.strip() and not FRAME_LINE.match(line):
            return line
    return ""


def normalise(text, masks):
    for mask in masks:
        text = mask.sub("<run>", text)
    for pattern, replacement in NORMALISE:
        text = pattern.sub(replacement, text)
    return text.strip()


def signature_text(result, masks):
    parts = [result.get("step"), first_error_line(result.get("error")), result.get("locator")]
    return " | ".join(normalise(part, masks) for part in parts if part)


def signature(outcome, text):
    return hashlib.sha1(f"{outcome}\n{text}".encode("utf-8")).hexdigest()[:12]


# ---------------------------------------------------------------- input

def load_results(path):
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError) as error:
        raise InputError(f"{path}: {error}") from None
    return validate_results(data, path)


def validate_results(data, name):
    if not isinstance(data, list):
        raise InputError(f"{name}: expected a JSON list of results")
    by_case = {}
    for index, result in enumerate(data):
        if not isinstance(result, dict) or not result.get("case"):
            raise InputError(f"{name}[{index}]: each result needs a 'case'")
        if result.get("outcome") not in OUTCOMES:
            raise InputError(f"{name}[{index}] {result['case']}: outcome must be one of {', '.join(OUTCOMES)}")
        if result["case"] in by_case:
            raise InputError(f"{name}: case {result['case']} appears twice")
        by_case[result["case"]] = result
    return by_case


def load_known(path):
    """case -> {ticket, pattern}"""
    known = {}
    try:
        with open(path, encoding="utf-8") as handle:
            rows = [line.rstrip("\n").split("\t") for line in handle]
    except OSError as error:
        raise InputError(f"{path}: {error}") from None
    for number, row in enumerate(rows, 1):
        if not row[0].strip() or row[0].startswith("#") or row[0].strip() == "case":
            continue
        row += ["", ""]
        pattern = row[2].strip()
        try:
            compiled = re.compile(pattern, re.IGNORECASE) if pattern else None
        except re.error as error:
            raise InputError(f"{path}:{number}: bad pattern: {error}") from None
        known[row[0].strip()] = {"ticket": row[1].strip(), "pattern": compiled}
    return known


# ---------------------------------------------------------------- labels

def label_run(current, previous, known, masks):
    """Return one labelled entry per case of `current` (passed and skipped cases carry no label)."""
    labelled = []
    for case, result in current.items():
        entry = dict(result)
        if result["outcome"] in NOT_RED:
            entry.update(signature=None, text=None, streak=0)
            labelled.append(entry)
            continue
        text = signature_text(result, masks)
        entry.update(signature=signature(result["outcome"], text), text=text)
        entry.update(compare(entry, previous.get(case) if previous else None, masks))
        entry.update(known_label(case, text, known))
        labelled.append(entry)
    return labelled


def compare(entry, before, masks):
    """NEW / SAME / CHANGED against the previous result of the same case."""
    if before is None or before["outcome"] in NOT_RED:
        return {"label": "NEW", "streak": 1, "was": None}
    was_text = before.get("text") or signature_text(before, masks)
    was = before.get("signature") or signature(before["outcome"], was_text)
    if was == entry["signature"]:
        return {"label": "SAME", "streak": int(before.get("streak") or 1) + 1, "was": None}
    return {"label": "CHANGED", "streak": 1, "was": f"{before['outcome']}: {was_text}"}


def known_label(case, text, known):
    entry = known.get(case)
    if not entry:
        return {"ticket": None}
    if entry["pattern"] and not entry["pattern"].search(text):
        return {"ticket": None, "note": f"known entry {entry['ticket']} does not match this failure"}
    return {"label": "KNOWN", "ticket": entry["ticket"]}


def is_regression(entry):
    return entry.get("label") == "NEW" and entry["outcome"] == "failed"


# ---------------------------------------------------------------- output

def write_outputs(labelled, out_dir, had_previous):
    os.makedirs(out_dir, exist_ok=True)
    reds = sorted((e for e in labelled if e.get("label")), key=sort_key)
    header = ["case", "outcome", "label", "regression", "streak", "signature", "ticket", "text", "was", "note"]
    with open(os.path.join(out_dir, "labels.tsv"), "w", encoding="utf-8") as handle:
        handle.write("\t".join(header) + "\n")
        for e in reds:
            row = [e["case"], e["outcome"], e["label"], "yes" if is_regression(e) else "", e["streak"],
                   e["signature"], e.get("ticket"), e["text"], e.get("was"), e.get("note")]
            handle.write("\t".join(tsv_cell(cell) for cell in row) + "\n")
    with open(os.path.join(out_dir, "summary.md"), "w", encoding="utf-8") as handle:
        handle.write(summary_markdown(labelled, reds, had_previous))
    with open(os.path.join(out_dir, "labelled.json"), "w", encoding="utf-8") as handle:
        json.dump(labelled, handle, indent=1, ensure_ascii=False)
        handle.write("\n")


def tsv_cell(value):
    return re.sub(r"[\t\r\n]+", " ", "" if value is None else str(value))


def sort_key(entry):
    return (not is_regression(entry), LABELS.index(entry["label"]), entry["case"])


def summary_markdown(labelled, reds, had_previous):
    lines = ["# Failure signatures", ""]
    if not had_previous:
        lines += ["No previous run: every red is NEW.", ""]
    regressions = [e for e in reds if is_regression(e)]
    lines += [f"{len(labelled)} cases, {len(reds)} red, {skipped_count(labelled)} skipped, "
              f"**{len(regressions)} regressions** (NEW and failed).", ""]
    outcomes = [o for o in OUTCOMES if o not in NOT_RED]
    lines += ["| label | " + " | ".join(outcomes) + " | total |", "|---" * (len(outcomes) + 2) + "|"]
    for label in LABELS:
        counts = [sum(1 for e in reds if e["label"] == label and e["outcome"] == o) for o in outcomes]
        lines.append(f"| {label} | " + " | ".join(map(str, counts)) + f" | {sum(counts)} |")
    lines.append("")
    if regressions:
        lines += ["## Regressions", ""] + [f"- `{e['case']}`: {md(e['text'])}" for e in regressions] + [""]
    for label in LABELS:
        group = [e for e in reds if e["label"] == label and not is_regression(e)]
        if not group:
            continue
        lines += [f"## {label} ({len(group)})", "", "| case | outcome | streak | detail |", "|---|---|---|---|"]
        lines += [f"| {e['case']} | {e['outcome']} | {e['streak']} | {md(detail(e))} |" for e in group]
        lines.append("")
    return "\n".join(lines)


def detail(entry):
    parts = [f"ticket {entry['ticket']}"] if entry.get("ticket") else []
    if entry.get("was"):
        parts.append(f"was {entry['was']}; now {entry['outcome']}: {entry['text']}")
    else:
        parts.append(entry["text"])
    if entry.get("note"):
        parts.append(entry["note"])
    return " · ".join(parts)


def md(text):
    return (text or "").replace("|", "\\|")


def skipped_count(labelled):
    return sum(1 for e in labelled if e["outcome"] == "skipped")


def counts_line(labelled):
    reds = [e for e in labelled if e.get("label")]
    by_label = " ".join(f"{label}={sum(1 for e in reds if e['label'] == label)}" for label in LABELS)
    return (f"{len(labelled)} cases, {len(reds)} red, {skipped_count(labelled)} skipped: {by_label}; "
            f"regressions {sum(map(is_regression, reds))}")


# ---------------------------------------------------------------- selftest

def selftest():
    masks = [re.compile(r"clone-[a-z0-9]+")]
    checks = []

    def check(name, condition):
        checks.append((name, bool(condition)))

    a = normalise("Timeout 30000ms waiting for row 4711 of clone-b7 at 2027-02-03T10:00:00Z", masks)
    b = normalise("Timeout 15s waiting for row 82 of clone-x9 at 2027-03-01T11:30:12Z", masks)
    check("durations, numbers, masks and dates normalise alike", a == b)
    check("uuid", normalise("id 3f2b1c9e-1d2a-4c3b-9e8f-0a1b2c3d4e5f", []) == "id <uuid>")
    check("path", normalise("in /home/ci/work/tests/claims.test:41:7", []) == "in <path>")
    check("drive-letter path", normalise(r"in C:\work\tests\claims.test", []) == "in <path>")
    check("url is not a path", "<path>" not in normalise("GET https://host.test/api/v1", []))
    check("id with digits", normalise("tenant acme12345 missing", []) == "tenant <id> missing")
    check("hex", normalise("commit 9f8e7d6c5b4a", []) == "commit <hex>")
    check("time", normalise("at 10:42:07", []) == "at <time>")
    check("address", normalise("on 10.0.4.17:8443 now", []) == "on <address> now")
    check("frames skipped", first_error_line("\n  > 41 | await x\n     |   ^\n  at foo (a.ts:1)\nError: boom") == "Error: boom")
    check("first line only", first_error_line("Error: boom\nmore detail") == "Error: boom")

    def run(cur, prev=None, known=None):
        current = validate_results(cur, "current")
        previous = validate_results(prev, "previous") if prev is not None else None
        return {e["case"]: e for e in label_run(current, previous, known or {}, masks)}

    fail = {"case": "C1", "outcome": "failed", "step": "Then the payment list shows 8 claims",
            "error": "expected 8 got 10"}
    first = run([fail])
    check("first run: NEW", first["C1"]["label"] == "NEW" and is_regression(first["C1"]))
    again = run([dict(fail, error="expected 9 got 11")], list(first.values()))
    check("same failure, other numbers: SAME with streak 2", again["C1"]["label"] == "SAME" and again["C1"]["streak"] == 2)
    third = run([fail], list(again.values()))
    check("streak accumulates", third["C1"]["streak"] == 3)
    changed = run([dict(fail, error="element not found")], [fail])
    check("other error: CHANGED with was", changed["C1"]["label"] == "CHANGED" and "expected" in changed["C1"]["was"])
    check("CHANGED is no regression", not is_regression(changed["C1"]))
    env = run([dict(fail, outcome="env")], [fail])
    check("outcome change: CHANGED", env["C1"]["label"] == "CHANGED")
    green = run([fail], [dict(fail, outcome="passed")])
    check("green before: NEW regression", green["C1"]["label"] == "NEW" and is_regression(green["C1"]))
    env_new = run([dict(fail, outcome="env")], [dict(fail, outcome="passed")])
    check("NEW env is no regression", env_new["C1"]["label"] == "NEW" and not is_regression(env_new["C1"]))
    absent = run([fail], [{"case": "C2", "outcome": "failed", "step": "x", "error": "y"}])
    check("absent before: NEW", absent["C1"]["label"] == "NEW")
    known = {"C1": {"ticket": "BUG-7", "pattern": re.compile("payment list", re.I)}}
    k = run([fail], [dict(fail, outcome="passed")], known)
    check("KNOWN wins", k["C1"]["label"] == "KNOWN" and k["C1"]["ticket"] == "BUG-7" and not is_regression(k["C1"]))
    miss = run([dict(fail, step="Then the list is empty")], None, known)
    check("pattern miss: not KNOWN, noted", miss["C1"]["label"] == "NEW" and "BUG-7" in miss["C1"]["note"])
    passed = run([dict(fail, outcome="passed")], [fail])
    check("passed carries no label", "label" not in passed["C1"] and passed["C1"]["streak"] == 0)
    skipped = run([dict(fail, outcome="skipped")], [fail])
    check("skipped carries no label or signature", "label" not in skipped["C1"]
          and skipped["C1"]["signature"] is None and skipped["C1"]["streak"] == 0)
    after_skip = run([fail], [dict(fail, outcome="skipped")])
    check("skipped before: NEW regression", after_skip["C1"]["label"] == "NEW" and is_regression(after_skip["C1"]))
    mixed = list(run([fail, dict(fail, case="C2", outcome="skipped")]).values())
    check("skipped counted apart", "1 red, 1 skipped" in summary_markdown(mixed, mixed[:1], False)
          and "1 red, 1 skipped" in counts_line(mixed))
    try:
        validate_results([fail, fail], "dup")
        check("duplicate case rejected", False)
    except InputError:
        check("duplicate case rejected", True)

    failed = [name for name, ok in checks if not ok]
    for name in failed:
        print(f"FAIL {name}")
    if failed:
        print(f"selftest FAILED: {len(failed)} of {len(checks)} checks")
        return 1
    print(f"selftest OK: {len(checks)} checks passed")
    return 0


# ---------------------------------------------------------------- main

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("current", nargs="?", help="results of this run (JSON list)")
    parser.add_argument("--previous", metavar="FILE", help="results or labelled.json of the previous run")
    parser.add_argument("--known", metavar="TSV", help="known reds: case, ticket, pattern")
    parser.add_argument("--mask", action="append", default=[], metavar="REGEX",
                        help="run or environment names to remove before hashing (repeatable)")
    parser.add_argument("--out-dir", metavar="DIR", help="where labels.tsv, summary.md and labelled.json go")
    parser.add_argument("--fail-on-regression", action="store_true", help="exit 3 when there are regressions")
    parser.add_argument("--selftest", action="store_true", help="run the built-in tests")
    args = parser.parse_args(argv)

    if args.selftest:
        return selftest()
    if not args.current or not args.out_dir:
        parser.error("give the current results file and --out-dir")
    try:
        masks = [re.compile(mask) for mask in args.mask]
    except re.error as error:
        parser.error(f"--mask: {error}")
    try:
        current = load_results(args.current)
        previous = load_results(args.previous) if args.previous else None
        known = load_known(args.known) if args.known else {}
    except InputError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    labelled = label_run(current, previous, known, masks)
    write_outputs(labelled, args.out_dir, previous is not None)
    print(counts_line(labelled))
    print(f"written: {os.path.join(args.out_dir, 'labels.tsv')}, summary.md, labelled.json")
    if args.fail_on_regression and any(map(is_regression, labelled)):
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
