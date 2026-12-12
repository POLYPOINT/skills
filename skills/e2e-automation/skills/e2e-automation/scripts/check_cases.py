#!/usr/bin/env python3
"""The coverage contract: check case batch files before (and after) they are
written to the test-management tool.

Nothing is written to the tool while this check fails. It proves mechanically
that the cases cover the analysis: every scenario has cases (or a written
reason why not), every expectation is verified by a case, every legacy row is
covered or classified, every host-dependent behaviour has a companion twin,
and every case meets the format rules.

Inputs:
  BATCH ...       case batch files cases/<batch>.json, or folders holding them
                  (a folder gives its *.json files except those whose name
                  starts with "_" and the config, catalogue and tree files)
  --config FILE   checker configuration (JSON). Paths in it are relative to it.

Batch file: {"batch", "cases": [...], "checks": [...], "legacy_rows": [...],
"twins": [...], "not_written": [...], "row_count_note"}. See the example in
assets/case-batch.example.json.

Config file keys (only "catalogue", "tree" and "legacy_row_counts" are needed):
  catalogue          JSON list of scenarios {id, status: active|merged|dropped,
                     merged_into?, expectations?: [..], batch?}. "batch" names the
                     batch that owns the scenario; without it a scenario's
                     coverage is checked only with --global.
  tree               JSON {area: {flow: suite id or null}}
  legacy_row_counts  {batch: number of legacy rows the analysis classified}
  enums              per field the allowed values, replacing the defaults:
                     layer E2E/API/Component; severity Blocker/Critical/Major/
                     Normal/Minor/Trivial; priority High/Medium/Low; automation
                     Manual/To be automated/Automated; behavior Positive/Negative
  manual_automation  the automation value that means manual (default "Manual")
  smoke_priority     the priority of the smoke set (default "High")
  title              {"min": 10, "max": 255, "warn_above": 120}
  smoke              {"min": 3, "cases_per_smoke_case": 8}: warn when an area has
                     more smoke cases than max(min, cases / cases_per_smoke_case)
  min_reason_length  {"obsolete": 15, "dropped": 15, "twin": 15, "not_written": 15}
  forbidden          extra patterns [{"pattern": regex, "why": text}], e.g.
                     environment ids and shared account logins
  disable_forbidden  names of default patterns to switch off: url, host, email,
                     token, credential, placeholder

What is checked (ERROR unless marked WARN):
  scenarios   every active scenario has an active case or a not_written entry
              with a reason; each case's scenario exists, is active and belongs
              to the case's batch
  checks      every check names a scenario, a text and existing active cases
              of its batch; every active case appears in at least one check;
              a scenario with cases has at least as many checks as the
              catalogue lists expectations for it
  legacy rows every row appears exactly once across the given batches, with
              covering cases or exactly one not_carried value:
              "OBSOLETE: <reason>", "DUPLICATE of <row>" (that row must be
              covered), "OTHER SCENARIO <id>" (a scenario of another batch) or
              "DROPPED: <reason>" (its scenario was dropped or deferred by the
              owner); the row count equals legacy_row_counts (WARN with a
              row_count_note)
  twins       host_dependent true: a case with runner companion; false: a
              reason and a case with runner browser
  format      required fields present and non-empty; enum values; runner
              browser|companion|human; status active|retired; runner human
              exactly when automation is manual; area and flow exist in the
              tree; keys unique; tags non-empty (WARN without the scenario id)
  title       length; starts with a capital letter, no bracket prefix, no
              trailing period, no ids; WARN when it looks like Title Case or is
              longer than warn_above
  steps       only Given/When/Then/And/But lines; first Given; exactly one
              When; at least one Then; no Then before the When; <placeholders>
              in the steps exactly when an examples table has those columns
  content     forbidden patterns in title, description, preconditions, steps
              and examples
  smoke       WARN when an area has too many smoke-priority cases

Modes:
  (default)   before writing to the tool
  --written   also: every active case has a tool_id (unique) and a suite_id
              equal to the tree's id for its area and flow
  --global    all batches together: OTHER SCENARIO rows are resolved against
              the other batches; unresolved ones are listed (WARN) and written
              to _foreign-rows.json next to the first batch file
  --selftest  run the built-in tests

Output: one line per finding "ERROR|WARN <batch> <key or row>: <message>",
then "OK: 0 errors, n warnings, m cases" or "FAILED: e errors, n warnings,
m cases". Exit codes: 0 no errors, 1 errors, 2 usage or unreadable input.

Example:
  check_cases.py --config cases/checker.json cases/expense-claims.json
  check_cases.py --config cases/checker.json --global --written cases/
"""
import argparse
import copy
import json
import os
import re
import sys

DEFAULT_ENUMS = {
    "layer": ["E2E", "API", "Component"],
    "severity": ["Blocker", "Critical", "Major", "Normal", "Minor", "Trivial"],
    "priority": ["High", "Medium", "Low"],
    "automation": ["Manual", "To be automated", "Automated"],
    "behavior": ["Positive", "Negative"],
}
DEFAULT_CONFIG = {
    "enums": DEFAULT_ENUMS,
    "manual_automation": "Manual",
    "smoke_priority": "High",
    "title": {"min": 10, "max": 255, "warn_above": 120},
    "smoke": {"min": 3, "cases_per_smoke_case": 8},
    "min_reason_length": {"obsolete": 15, "dropped": 15, "twin": 15, "not_written": 15},
    "forbidden": [],
    "disable_forbidden": [],
}
CONFIG_KEYS = set(DEFAULT_CONFIG) | {"catalogue", "tree", "legacy_row_counts"}
# name, pattern, why, whether the match may be printed
DEFAULT_FORBIDDEN = [
    ("url", r"\b(?:https?|ftp)://\S+", "URL", True),
    ("host", r"\blocalhost\b|\b\d{1,3}(?:\.\d{1,3}){3}\b"
             r"|(?<![@./\w-])[a-z0-9-]+(?:\.[a-z0-9-]+)+\.[a-z]{2,}\b"
             r"|(?<![@./\w-])[a-z0-9-]+\.(?:com|net|org|io|dev|app|cloud|local|internal|test|example|invalid)\b",
     "host name", True),
    ("email", r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b", "e-mail address", True),
    ("token", r"\b[0-9a-fA-F]{32,}\b|\beyJ[\w-]{8,}\.[\w-]{8,}\."
              r"|\b(?=[\w+/-]*\d)(?=[\w+/-]*[a-z])(?=[\w+/-]*[A-Z])[\w+/-]{32,}", "token- or hash-like value", False),
    ("credential", r"(?i)\b(?:password|passwd|secret|api[ _-]?key|token)\s*[:=]\s*\S", "credential", False),
    ("placeholder", r"\{\{[^}]*\}\}|\$\{[^}]*\}", "template placeholder", True),
]
RUNNERS = ("browser", "companion", "human")
STATUSES = ("active", "retired")
TEXT_FIELDS = ("key", "scenario", "area", "flow", "title", "description", "preconditions", "steps",
               "layer", "severity", "priority", "automation", "runner", "behavior", "status")
NON_EMPTY_LISTS = ("tested_by", "tags", "sources")
SCANNED_FIELDS = ("title", "description", "preconditions", "steps")
STEP_LINE = re.compile(r"^(Given|When|Then|And|But)\s+\S")
PLACEHOLDER = re.compile(r"<([^<>\n]+)>")
ID_IN_TITLE = re.compile(r"\b[A-Z]{2,}[-_]\d+")
NOT_CARRIED = [
    ("OBSOLETE", re.compile(r"^OBSOLETE:\s*(.*)$")),
    ("DUPLICATE", re.compile(r"^DUPLICATE of (\S+)")),
    ("OTHER", re.compile(r"^OTHER SCENARIO (\S+)$")),
    ("DROPPED", re.compile(r"^DROPPED:\s*(.*)$")),
]
REASONED = ("OBSOLETE", "DROPPED")
ALL = "(all)"


class InputError(Exception):
    """A config, catalogue, tree or batch file that cannot be read."""


class Findings:
    def __init__(self):
        self.lines = []

    def error(self, batch, where, message):
        self.lines.append(("ERROR", batch, where, message))

    def warn(self, batch, where, message):
        self.lines.append(("WARN", batch, where, message))

    def count(self, severity):
        return sum(1 for line in self.lines if line[0] == severity)

    def has(self, severity, text):
        return any(line[0] == severity and text in line[3] for line in self.lines)


# ---------------------------------------------------------------- loading

def load_json(path):
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError) as error:
        raise InputError(f"{path}: {error}") from None


def load_config(path):
    raw = load_json(path)
    if not isinstance(raw, dict):
        raise InputError(f"{path}: the config must be a JSON object")
    unknown = set(raw) - CONFIG_KEYS
    if unknown:
        raise InputError(f"{path}: unknown config keys {sorted(unknown)}")
    for key in ("catalogue", "tree", "legacy_row_counts"):
        if key not in raw:
            raise InputError(f"{path}: config key {key!r} is missing")
    base = os.path.dirname(os.path.abspath(path))
    config = make_config(raw)
    catalogue = os.path.abspath(os.path.join(base, raw["catalogue"]))
    tree = os.path.abspath(os.path.join(base, raw["tree"]))
    config["files"] = {os.path.abspath(path), catalogue, tree}
    config["catalogue"] = load_json(catalogue)
    config["tree"] = load_json(tree)
    return config


def make_config(raw):
    """Defaults overlaid with `raw` (one level deep for the dict-valued keys)."""
    config = copy.deepcopy(DEFAULT_CONFIG)
    for key, value in raw.items():
        if isinstance(config.get(key), dict) and isinstance(value, dict):
            config[key].update(value)
        else:
            config[key] = value
    return config


class Context:
    """The config with the catalogue indexed and the forbidden patterns compiled."""

    def __init__(self, config):
        self.config = config
        catalogue = config["catalogue"]
        if not isinstance(catalogue, list) or not all(isinstance(s, dict) and s.get("id") for s in catalogue):
            raise InputError("the catalogue must be a JSON list of objects with an 'id'")
        self.scenarios = {s["id"]: s for s in catalogue}
        bad = [s["id"] for s in catalogue if s.get("status") not in ("active", "merged", "dropped")]
        if bad:
            raise InputError(f"catalogue: status must be active, merged or dropped (see {bad[:5]})")
        self.tree = config["tree"]
        if not isinstance(self.tree, dict) or not all(isinstance(f, dict) for f in self.tree.values()):
            raise InputError("the tree must be a JSON object {area: {flow: suite id or null}}")
        disabled = set(config["disable_forbidden"])
        patterns = [(rx, why, show) for name, rx, why, show in DEFAULT_FORBIDDEN if name not in disabled]
        patterns += [(p["pattern"], p.get("why", "project rule"), True) for p in config["forbidden"]]
        try:
            self.forbidden = [(re.compile(rx), why, show) for rx, why, show in patterns]
        except re.error as error:
            raise InputError(f"forbidden pattern: {error}") from None


def batch_files(paths, skip):
    """Expand folders to their *.json files, leaving out "_" files and the files in `skip`."""
    files = []
    for path in paths:
        if os.path.isdir(path):
            names = sorted(name for name in os.listdir(path) if name.endswith(".json") and not name.startswith("_"))
            files += [p for p in (os.path.join(path, n) for n in names) if os.path.abspath(p) not in skip]
        else:
            files.append(path)
    return files


# ---------------------------------------------------------------- one case

def check_case(case, batch, ctx, out):
    key = case.get("key") or "?"
    missing = [f for f in TEXT_FIELDS if not isinstance(case.get(f), str) or not case[f].strip()]
    missing += [f for f in NON_EMPTY_LISTS if not isinstance(case.get(f), list) or not case[f]]
    if not isinstance(case.get("requirements"), list):
        missing.append("requirements")
    if missing:
        out.error(batch, key, f"missing or empty fields: {', '.join(missing)}")
    if not isinstance(case.get("regression"), bool):
        out.error(batch, key, "regression must be true or false")
    check_values(case, batch, key, ctx, out)
    if isinstance(case.get("title"), str) and case["title"]:
        check_title(case, batch, key, ctx, out)
    if isinstance(case.get("steps"), str) and case["steps"].strip():
        check_steps(case["steps"], batch, key, out)
        check_examples(case, batch, key, out)
    check_content(case, batch, key, ctx, out)


def check_values(case, batch, key, ctx, out):
    config = ctx.config
    for field, allowed in config["enums"].items():
        if case.get(field) not in allowed:
            out.error(batch, key, f"{field} {case.get(field)!r} is not one of {', '.join(allowed)}")
    if case.get("runner") not in RUNNERS:
        out.error(batch, key, f"runner {case.get('runner')!r} is not one of {', '.join(RUNNERS)}")
    if case.get("status") not in STATUSES:
        out.error(batch, key, f"status {case.get('status')!r} is not one of {', '.join(STATUSES)}")
    if (case.get("runner") == "human") != (case.get("automation") == config["manual_automation"]):
        out.error(batch, key, f"runner human goes with automation {config['manual_automation']!r}, and only it")
    area, flow = case.get("area"), case.get("flow")
    if area not in ctx.tree or flow not in ctx.tree[area]:
        out.error(batch, key, f"area / flow {area!r} / {flow!r} is not in the tree")
    tags = case.get("tags") or []
    if case.get("scenario") and case["scenario"] not in tags:
        out.warn(batch, key, f"tags do not hold the scenario id {case['scenario']}")


def check_title(case, batch, key, ctx, out):
    title, limits = case["title"], ctx.config["title"]
    if not limits["min"] <= len(title) <= limits["max"]:
        out.error(batch, key, f"title length {len(title)} is outside {limits['min']}..{limits['max']}")
    elif len(title) > limits["warn_above"]:
        out.warn(batch, key, f"title is {len(title)} characters; keep it under {limits['warn_above']}")
    if title[0] in "[(":
        out.error(batch, key, "title starts with a bracket prefix")
    elif not title[0].isupper():
        out.error(batch, key, "title must start with a capital letter (sentence case)")
    if title.rstrip().endswith("."):
        out.error(batch, key, "title ends with a period")
    ids = {case.get("key"), case.get("scenario")} - {None, ""}
    if ID_IN_TITLE.search(title) or any(i in title for i in ids):
        out.error(batch, key, "title holds an id; ids go in tags")
    words = [w for w in re.findall(r"[A-Za-z][\w'-]*", title)[1:] if len(w) > 3]
    if len(words) >= 3 and sum(w[0].isupper() for w in words) * 2 > len(words):
        out.warn(batch, key, "title looks like Title Case; use sentence case")


def check_steps(steps, batch, key, out):
    lines = [line.strip() for line in steps.splitlines() if line.strip()]
    for line in lines:
        if not STEP_LINE.match(line):
            out.error(batch, key, f"step is not Given/When/Then/And/But: {line[:60]!r}")
    words = [line.split()[0] for line in lines if STEP_LINE.match(line)]
    if not words or words[0] != "Given":
        out.error(batch, key, "the first step must be a Given")
    whens = [i for i, w in enumerate(words) if w == "When"]
    thens = [i for i, w in enumerate(words) if w == "Then"]
    if len(whens) != 1:
        out.error(batch, key, f"exactly one When per case (one behaviour), found {len(whens)}")
    if not thens:
        out.error(batch, key, "no Then step")
    elif whens and thens[0] < whens[0]:
        out.error(batch, key, "a Then comes before the When")


def check_examples(case, batch, key, out):
    used = set(PLACEHOLDER.findall(case["steps"]))
    examples = case.get("examples")
    if not examples:
        if used:
            out.error(batch, key, f"steps use {sorted(used)} but there is no examples table")
        return
    columns, rows = examples.get("columns"), examples.get("rows")
    if not isinstance(columns, list) or not columns or len(set(columns)) != len(columns):
        out.error(batch, key, "examples need a list of distinct columns")
        return
    if not isinstance(rows, list) or not rows:
        out.error(batch, key, "examples need at least one row")
    elif any(not isinstance(row, list) or len(row) != len(columns) for row in rows):
        out.error(batch, key, f"every examples row needs {len(columns)} values")
    if used - set(columns):
        out.error(batch, key, f"placeholders without an examples column: {sorted(used - set(columns))}")
    if set(columns) - used:
        out.error(batch, key, f"examples columns not used in the steps: {sorted(set(columns) - used)}")


def check_content(case, batch, key, ctx, out):
    texts = [(field, case.get(field)) for field in SCANNED_FIELDS]
    examples = case.get("examples") or {}
    cells = [str(cell) for row in examples.get("rows") or [] if isinstance(row, list) for cell in row]
    texts.append(("examples", " | ".join(cells)))
    for field, text in texts:
        if not isinstance(text, str):
            continue
        for pattern, why, show in ctx.forbidden:
            match = pattern.search(text)
            if match:
                shown = f": {match.group(0)!r}" if show else ""
                out.error(batch, key, f"forbidden content in {field} ({why}){shown}")


def check_written(case, batch, ctx, out):
    key = case.get("key") or "?"
    if case.get("tool_id") in (None, ""):
        out.error(batch, key, "no tool_id: not written to the tool yet")
    expected = ctx.tree.get(case.get("area"), {}).get(case.get("flow"))
    if expected is None:
        out.error(batch, key, "the tree has no suite id for this area / flow")
    elif case.get("suite_id") != expected:
        out.error(batch, key, f"suite_id {case.get('suite_id')!r} is not the flow's suite {expected!r}")


# ---------------------------------------------------------------- one batch

class Batch:
    """One batch file with its cases indexed."""

    def __init__(self, data, path):
        self.path = path
        self.data = data if isinstance(data, dict) else {}
        self.name = self.data.get("batch") or os.path.basename(path)
        self.cases = [c for c in self.list("cases") if isinstance(c, dict)]
        self.by_key = {c.get("key"): c for c in self.cases}
        self.active = {k: c for k, c in self.by_key.items() if c.get("status") == "active"}

    def list(self, field):
        value = self.data.get(field)
        return value if isinstance(value, list) else []


def check_batch_shape(batch, out):
    if not batch.data:
        out.error(batch.name, "-", "the batch file must be a JSON object")
        return
    if not isinstance(batch.data.get("batch"), str) or not batch.data.get("batch"):
        out.error(batch.name, "-", "field 'batch' (the batch name) is missing")
    for field in ("cases", "checks", "legacy_rows", "twins", "not_written"):
        if not isinstance(batch.data.get(field), list):
            out.error(batch.name, "-", f"field {field!r} must be a list (may be empty)")


def check_case_refs(keys, batch, where, out):
    """Return the referenced active cases; report unknown and retired keys."""
    cases = []
    for key in keys if isinstance(keys, list) else []:
        if key not in batch.by_key:
            out.error(batch.name, where, f"unknown case {key} (not in this batch)")
        elif key not in batch.active:
            out.error(batch.name, where, f"case {key} is retired")
        else:
            cases.append(batch.active[key])
    return cases


def check_case_scenarios(batch, ctx, out):
    for key, case in batch.active.items():
        scenario = ctx.scenarios.get(case.get("scenario"))
        if not scenario:
            out.error(batch.name, key, f"scenario {case.get('scenario')!r} is not in the catalogue")
        elif scenario["status"] != "active":
            target = f" into {scenario['merged_into']}" if scenario.get("merged_into") else ""
            out.error(batch.name, key, f"scenario {scenario['id']} is {scenario['status']}{target}")
        elif scenario.get("batch") not in (None, batch.name):
            out.error(batch.name, key, f"scenario {scenario['id']} belongs to batch {scenario['batch']}")


def check_checks(batch, ctx, out):
    listed = set()
    for index, check in enumerate(batch.list("checks")):
        where = f"checks[{index}]"
        if not isinstance(check, dict):
            out.error(batch.name, where, "a check must be an object")
            continue
        if check.get("scenario") not in ctx.scenarios:
            out.error(batch.name, where, f"scenario {check.get('scenario')!r} is not in the catalogue")
        if not str(check.get("check") or "").strip():
            out.error(batch.name, where, "the check text is empty")
        if not check.get("cases"):
            out.error(batch.name, where, "the check lists no case")
        listed.update(c["key"] for c in check_case_refs(check.get("cases"), batch, where, out))
    for key in batch.active:
        if key not in listed:
            out.error(batch.name, key, "case is not in any check")


def check_legacy_rows(batch, ctx, out):
    """Validate the rows of one batch; return (DUPLICATE targets, OTHER SCENARIO rows)."""
    duplicates, others = [], []
    minimum = ctx.config["min_reason_length"]
    for row in batch.list("legacy_rows"):
        rid = row.get("row") if isinstance(row, dict) else None
        if not rid:
            out.error(batch.name, "legacy_rows", "a row without a 'row' id")
            continue
        if not str(row.get("verdict") or "").strip():
            out.error(batch.name, rid, "the row has no verdict")
        carried = (row.get("not_carried") or "").strip()
        if row.get("cases"):
            check_case_refs(row["cases"], batch, rid, out)
            if carried:
                out.error(batch.name, rid, "the row has covering cases and a not_carried value; keep one")
            continue
        kind, value = parse_not_carried(carried)
        if kind is None:
            out.error(batch.name, rid, "no covering case and no valid not_carried "
                      "(OBSOLETE: <reason> | DUPLICATE of <row> | OTHER SCENARIO <id> | DROPPED: <reason>)")
        elif kind in REASONED and len(value) < minimum[kind.lower()]:
            out.error(batch.name, rid, f"{kind} needs a reason of at least {minimum[kind.lower()]} characters")
        elif kind == "DUPLICATE":
            duplicates.append((rid, value))
        elif kind == "OTHER":
            check_other_scenario(batch, rid, value, ctx, out)
            others.append({"batch": batch.name, "row": rid, "scenario": value, "verdict": row.get("verdict")})
    return duplicates, others


def parse_not_carried(text):
    for kind, pattern in NOT_CARRIED:
        match = pattern.match(text)
        if match:
            return kind, match.group(1).strip()
    return None, None


def check_other_scenario(batch, rid, scenario_id, ctx, out):
    scenario = ctx.scenarios.get(scenario_id)
    if not scenario:
        out.error(batch.name, rid, f"OTHER SCENARIO {scenario_id} is not in the catalogue")
    elif scenario.get("batch") == batch.name or any(c.get("scenario") == scenario_id for c in batch.active.values()):
        out.error(batch.name, rid, f"{scenario_id} is a scenario of this batch: list its cases instead")


def check_row_count(batch, ctx, out):
    counts = ctx.config["legacy_row_counts"]
    rows = len(batch.list("legacy_rows"))
    if batch.name not in counts:
        out.error(batch.name, "legacy_rows", "legacy_row_counts in the config has no entry for this batch")
    elif rows != counts[batch.name]:
        message = f"{rows} legacy rows listed, the analysis classified {counts[batch.name]}"
        note = batch.data.get("row_count_note")
        if note:
            out.warn(batch.name, "legacy_rows", f"{message} (note: {note})")
        else:
            out.error(batch.name, "legacy_rows", f"{message}; fix the list or explain it in row_count_note")


def check_twins(batch, ctx, out):
    minimum = ctx.config["min_reason_length"]["twin"]
    for index, twin in enumerate(batch.list("twins")):
        where = f"twins[{index}]"
        if not isinstance(twin, dict):
            out.error(batch.name, where, "a twin entry must be an object")
            continue
        if twin.get("scenario") not in ctx.scenarios:
            out.error(batch.name, where, f"scenario {twin.get('scenario')!r} is not in the catalogue")
        if not str(twin.get("behavior") or "").strip():
            out.error(batch.name, where, "the twin entry names no behavior")
        runners = {c.get("runner") for c in check_case_refs(twin.get("cases"), batch, where, out)}
        if twin.get("host_dependent") is True:
            if "companion" not in runners:
                out.error(batch.name, where, "host-dependent behaviour without a companion case")
        elif twin.get("host_dependent") is False:
            if len(str(twin.get("reason") or "").strip()) < minimum:
                out.error(batch.name, where, f"not host-dependent needs a reason of at least {minimum} characters")
            if "browser" not in runners:
                out.error(batch.name, where, "not host-dependent needs a browser case")
        else:
            out.error(batch.name, where, "host_dependent must be true or false")


def check_not_written(batch, ctx, out):
    minimum = ctx.config["min_reason_length"]["not_written"]
    for entry in batch.list("not_written"):
        scenario_id = entry.get("scenario") if isinstance(entry, dict) else None
        if scenario_id not in ctx.scenarios:
            out.error(batch.name, str(scenario_id), "not_written names a scenario that is not in the catalogue")
        elif len(str(entry.get("reason") or "").strip()) < minimum:
            out.error(batch.name, scenario_id, f"not_written needs a reason of at least {minimum} characters")


# ---------------------------------------------------------------- across batches

def check_keys(batches, out):
    seen = {}
    for batch in batches:
        for case in batch.cases:
            key = case.get("key")
            if key in seen:
                out.error(batch.name, str(key), f"key also used in batch {seen[key]}")
            seen.setdefault(key, batch.name)


def check_scenario_coverage(batches, ctx, global_mode, out):
    names = {b.name for b in batches}
    in_scope = [s for s in ctx.scenarios.values() if global_mode or s.get("batch") in names]
    if not global_mode and not any(s.get("batch") for s in ctx.scenarios.values()):
        out.warn(ALL, "catalogue", "no scenario names its batch: scenario coverage is checked only with --global")
    cases = [c for b in batches for c in b.active.values()]
    not_written = {e.get("scenario") for b in batches for e in b.list("not_written") if isinstance(e, dict)}
    checks = [c for b in batches for c in b.list("checks") if isinstance(c, dict)]
    for scenario in in_scope:
        sid, owner = scenario["id"], scenario.get("batch") or ALL
        has_case = any(c.get("scenario") == sid for c in cases)
        if scenario["status"] != "active":
            continue
        if not has_case and sid not in not_written:
            out.error(owner, sid, "active scenario has no case and no not_written entry")
        elif has_case and sid in not_written:
            out.error(owner, sid, "scenario has cases and a not_written entry")
        expected = len(scenario.get("expectations") or [])
        listed = sum(1 for c in checks if c.get("scenario") == sid)
        if has_case and listed < expected:
            out.error(owner, sid, f"{listed} checks for {expected} expectations in the catalogue: "
                      "every expectation needs a check")


def check_rows_across(batches, duplicates, out):
    rows = {}
    for batch in batches:
        for row in batch.list("legacy_rows"):
            if isinstance(row, dict) and row.get("row"):
                if row["row"] in rows:
                    out.error(batch.name, row["row"], f"row is listed twice (also in batch {rows[row['row']][0]})")
                rows.setdefault(row["row"], (batch.name, row))
    for batch_name, rid, target in duplicates:
        if target == rid:
            out.error(batch_name, rid, "DUPLICATE of itself")
        elif target not in rows:
            out.error(batch_name, rid, f"DUPLICATE of {target}, which is not a listed row")
        elif not rows[target][1].get("cases"):
            out.error(batch_name, rid, f"DUPLICATE of {target}, which is not covered by a case")


def resolve_foreign(batches, others, out):
    """Return the OTHER SCENARIO rows whose scenario has no active case in another given batch."""
    unresolved = []
    for entry in others:
        covered = any(c.get("scenario") == entry["scenario"]
                      for b in batches if b.name != entry["batch"] for c in b.active.values())
        if not covered:
            out.warn(entry["batch"], entry["row"], f"OTHER SCENARIO {entry['scenario']} has no case in the given "
                     "batches (listed in _foreign-rows.json)")
            unresolved.append(entry)
    return unresolved


def check_smoke(batches, ctx, out):
    smoke = ctx.config["smoke"]
    priority = ctx.config["smoke_priority"]
    scope = batches[0].name if len(batches) == 1 else ALL
    areas = {}
    for case in (c for b in batches for c in b.active.values()):
        areas.setdefault(case.get("area"), []).append(case)
    for area, cases in sorted(areas.items(), key=lambda item: str(item[0])):
        high = sum(1 for c in cases if c.get("priority") == priority)
        limit = max(smoke["min"], len(cases) // smoke["cases_per_smoke_case"])
        if high > limit:
            out.warn(scope, f"area {area!r}", f"{high} {priority}-priority cases of {len(cases)} "
                     f"(the smoke set should stay at {limit} or fewer)")


def check_tool_ids(batches, out):
    seen = {}
    for batch in batches:
        for key, case in batch.active.items():
            tool_id = case.get("tool_id")
            if tool_id not in (None, ""):
                if tool_id in seen:
                    out.error(batch.name, key, f"tool_id {tool_id} is also used by case {seen[tool_id]}")
                seen.setdefault(tool_id, key)


def check_all(batches, ctx, written=False, global_mode=False):
    """Run every check; return (findings, unresolved foreign rows)."""
    out = Findings()
    duplicates, others = [], []
    for batch in batches:
        check_batch_shape(batch, out)
        for case in batch.cases:
            check_case(case, batch.name, ctx, out)
            if written and case.get("status") == "active":
                check_written(case, batch.name, ctx, out)
        check_case_scenarios(batch, ctx, out)
        check_checks(batch, ctx, out)
        batch_duplicates, batch_others = check_legacy_rows(batch, ctx, out)
        duplicates += [(batch.name, rid, target) for rid, target in batch_duplicates]
        others += batch_others
        check_row_count(batch, ctx, out)
        check_twins(batch, ctx, out)
        check_not_written(batch, ctx, out)
    check_keys(batches, out)
    check_scenario_coverage(batches, ctx, global_mode, out)
    check_rows_across(batches, duplicates, out)
    check_smoke(batches, ctx, out)
    if written:
        check_tool_ids(batches, out)
    foreign = resolve_foreign(batches, others, out) if global_mode else []
    return out, foreign


# ---------------------------------------------------------------- selftest

def sample():
    """A small valid catalogue, tree, config and batch for the selftest."""
    catalogue = [
        {"id": "S-01", "status": "active", "batch": "b1", "expectations": ["status submitted", "listed"]},
        {"id": "S-02", "status": "active", "batch": "b1"},
        {"id": "S-03", "status": "merged", "merged_into": "S-01", "batch": "b1"},
        {"id": "S-04", "status": "active", "batch": "b2"},
    ]
    tree = {"Claims": {"Submit": 11, "Approve": 12}}
    config = make_config({"catalogue": catalogue, "tree": tree, "legacy_row_counts": {"b1": 4, "b2": 0}})

    def case(key, scenario, title, steps, runner="browser", automation="To be automated", **extra):
        return dict({"key": key, "scenario": scenario, "area": "Claims", "flow": "Submit", "title": title,
                     "description": "Checks the claim flow.", "preconditions": "Expense claims are switched on",
                     "steps": steps, "layer": "E2E", "severity": "Major", "priority": "Medium", "tested_by": ["QA"],
                     "automation": automation, "runner": runner, "behavior": "Positive", "regression": True,
                     "tags": [scenario], "sources": ["R-1"], "requirements": [], "tool_id": None,
                     "suite_id": None, "status": "active"}, **extra)

    steps = "Given a draft claim\nWhen the employee submits it\nThen it shows as submitted\nAnd it is listed"
    batch = {
        "batch": "b1",
        "cases": [
            case("S-01.1", "S-01", "Employee submits a draft claim and sees it submitted", steps),
            case("S-01.2", "S-01", "Employee submits a claim opened from the mobile companion", steps,
                 runner="companion"),
            case("S-02.1", "S-02", "Employee sees the claim list in the chosen language",
                 "Given the language is <language>\nWhen the employee opens the list\nThen the title reads <title>",
                 examples={"columns": ["language", "title"], "rows": [["English", "Expense claims"]]}),
        ],
        "checks": [{"scenario": "S-01", "check": "status submitted", "cases": ["S-01.1", "S-01.2"]},
                   {"scenario": "S-01", "check": "listed", "cases": ["S-01.1"]},
                   {"scenario": "S-02", "check": "title per language", "cases": ["S-02.1"]}],
        "legacy_rows": [{"row": "R-1", "verdict": "current", "cases": ["S-01.1"], "not_carried": None},
                        {"row": "R-2", "verdict": "duplicate", "cases": [], "not_carried": "DUPLICATE of R-1"},
                        {"row": "R-3", "verdict": "elsewhere", "cases": [], "not_carried": "OTHER SCENARIO S-04"},
                        {"row": "R-4", "verdict": "dropped", "cases": [],
                         "not_carried": "DROPPED: receipt capture by photo was deferred"}],
        "twins": [{"scenario": "S-01", "behavior": "submit from the client", "host_dependent": True,
                   "reason": "the client passes the context", "cases": ["S-01.2"]}],
        "not_written": [],
        "row_count_note": None,
    }
    return config, batch


def selftest():
    config, base = sample()
    ctx = Context(config)
    results = []

    def run(change=None, written=False, global_mode=False, extra=None):
        data = copy.deepcopy(base)
        if change:
            change(data)
        batches = [Batch(data, "b1.json")] + [Batch(e, "b2.json") for e in extra or []]
        return check_all(batches, ctx, written, global_mode)

    def expect(name, change, severity, text, **options):
        out, _ = run(change, **options)
        ok = out.has(severity, text)
        results.append((name, ok, out))

    clean, _ = run()
    results.append(("the sample passes", clean.count("ERROR") == 0 and clean.count("WARN") == 0, clean))

    def step(text):
        return lambda d: d["cases"][0].update(steps=text)

    expect("Then before When", step("Given a\nThen b\nWhen c\nThen d"), "ERROR", "Then comes before the When")
    expect("two Whens", step("Given a\nWhen b\nWhen c\nThen d"), "ERROR", "exactly one When")
    expect("first step Given", step("When b\nThen d"), "ERROR", "first step must be a Given")
    expect("no Then", step("Given a\nWhen b"), "ERROR", "no Then step")
    expect("free-text line", step("Given a\nWhen b\nClick save\nThen d"), "ERROR", "is not Given/When/Then")
    expect("placeholder without examples", step("Given a <x>\nWhen b\nThen c"), "ERROR", "no examples table")
    expect("unused column", lambda d: d["cases"][2]["examples"]["columns"].__setitem__(1, "heading"),
           "ERROR", "placeholders without an examples column")
    expect("short examples row", lambda d: d["cases"][2]["examples"]["rows"].append(["French"]),
           "ERROR", "every examples row needs 2 values")
    expect("id in title", lambda d: d["cases"][0].update(title="S-01 employee submits a claim"),
           "ERROR", "title holds an id")
    expect("trailing period", lambda d: d["cases"][0].update(title="Employee submits a claim."),
           "ERROR", "ends with a period")
    expect("bracket prefix", lambda d: d["cases"][0].update(title="[E2E] Employee submits a claim"),
           "ERROR", "bracket prefix")
    expect("lower-case start", lambda d: d["cases"][0].update(title="employee submits a claim"),
           "ERROR", "capital letter")
    expect("Title Case", lambda d: d["cases"][0].update(title="Employee Submits Draft Claim Today"),
           "WARN", "Title Case")
    expect("bad enum", lambda d: d["cases"][0].update(severity="Huge"), "ERROR", "severity 'Huge'")
    expect("human needs Manual", lambda d: d["cases"][0].update(runner="human"), "ERROR", "runner human")
    expect("Manual needs human", lambda d: d["cases"][0].update(automation="Manual"), "ERROR", "runner human")
    expect("unknown flow", lambda d: d["cases"][0].update(flow="Delete"), "ERROR", "not in the tree")
    expect("empty field", lambda d: d["cases"][0].update(preconditions=" "), "ERROR", "preconditions")
    expect("empty tags", lambda d: d["cases"][0].update(tags=[]), "ERROR", "tags")
    expect("URL", lambda d: d["cases"][0].update(description="See https://wiki.example/page"), "ERROR", "URL")
    expect("host", lambda d: d["cases"][0].update(preconditions="Server app.stage.example is up"), "ERROR", "host")
    expect("e-mail", lambda d: d["cases"][0].update(description="Mail ann@corp.test"), "ERROR", "e-mail")
    expect("token", lambda d: d["cases"][0].update(description="Hash " + "ab12" * 10), "ERROR", "token")
    expect("placeholder", lambda d: d["cases"][0].update(description="For {{tenant}}"), "ERROR", "template")
    def uncheck_first_case(d):
        d["checks"].pop(1)
        d["checks"][0]["cases"].remove("S-01.1")

    def drop_s02(d):
        d["cases"].pop(2)
        d["checks"].pop(2)

    def drop_s02_with_short_reason(d):
        drop_s02(d)
        d["not_written"].append({"scenario": "S-02", "reason": "later"})

    def drop_two_rows(d):
        del d["legacy_rows"][1:]

    def drop_row_with_note(d):
        d["legacy_rows"].pop(2)
        d["row_count_note"] = "two rows were empty pages"

    def many_smoke_cases(d):
        d["cases"].append(dict(d["cases"][0], key="S-01.3"))
        d["checks"][0]["cases"].append("S-01.3")
        for c in d["cases"]:
            c["priority"] = "High"

    def write_ids(tool_ids, suite_id):
        return lambda d: [c.update(tool_id=t, suite_id=suite_id) for c, t in zip(d["cases"], tool_ids)]

    expect("case without check", uncheck_first_case, "ERROR", "not in any check")
    expect("check with unknown case", lambda d: d["checks"][0]["cases"].append("S-09.1"), "ERROR", "unknown case")
    expect("too few checks", lambda d: d["checks"].pop(1), "ERROR", "1 checks for 2 expectations")
    expect("scenario without case", drop_s02, "ERROR", "has no case")
    expect("not_written short reason", drop_s02_with_short_reason, "ERROR", "reason of at least")
    expect("case on merged scenario", lambda d: d["cases"][2].update(scenario="S-03", tags=["S-03"]),
           "ERROR", "S-03 is merged into S-01")
    expect("bad not_carried", lambda d: d["legacy_rows"][1].update(not_carried="gone"), "ERROR", "no valid")
    expect("short OBSOLETE", lambda d: d["legacy_rows"][1].update(not_carried="OBSOLETE: old"), "ERROR", "OBSOLETE")
    expect("short DROPPED", lambda d: d["legacy_rows"][3].update(not_carried="DROPPED: later"),
           "ERROR", "DROPPED needs a reason of at least 15")
    expect("DUPLICATE of uncovered", lambda d: d["legacy_rows"][1].update(not_carried="DUPLICATE of R-3"),
           "ERROR", "not covered")
    expect("row twice", lambda d: d["legacy_rows"].append(dict(d["legacy_rows"][0])), "ERROR", "listed twice")
    expect("row count", drop_two_rows, "ERROR", "the analysis classified 4")
    expect("row count with note", drop_row_with_note, "WARN", "two rows were empty pages")
    expect("OTHER SCENARIO own batch", lambda d: d["legacy_rows"][2].update(not_carried="OTHER SCENARIO S-02"),
           "ERROR", "scenario of this batch")
    expect("twin without companion", lambda d: d["twins"][0].update(cases=["S-01.1"]), "ERROR", "companion")
    expect("twin no reason", lambda d: d["twins"][0].update(host_dependent=False, reason=""), "ERROR", "reason")
    expect("written: tool_id", None, "ERROR", "no tool_id", written=True)
    written_ok, _ = run(write_ids([1, 2, 3], 11), written=True)
    results.append(("written: complete ids pass", written_ok.count("ERROR") == 0, written_ok))
    expect("written: suite_id", write_ids([1, 2, 3], 99), "ERROR", "is not the flow's suite 11", written=True)
    expect("written: duplicate tool_id", write_ids([7, 7, 8], 11), "ERROR", "also used by case", written=True)
    expect("smoke", many_smoke_cases, "WARN", "High-priority cases of 4")
    expect("global: unresolved foreign row", None, "WARN", "OTHER SCENARIO S-04 has no case", global_mode=True)
    b2 = {"batch": "b2", "cases": [dict(base["cases"][0], key="S-01.1")], "checks": [], "legacy_rows": [],
          "twins": [], "not_written": []}
    expect("duplicate key across batches", None, "ERROR", "key also used in batch b1", extra=[b2])
    _, foreign = run(global_mode=True)
    results.append(("global: foreign list", [f["row"] for f in foreign] == ["R-3"], None))

    failed = [(name, out) for name, ok, out in results if not ok]
    for name, out in failed:
        print(f"FAIL {name}")
        for line in (out.lines if out else []):
            print("     ", *line)
    if failed:
        print(f"selftest FAILED: {len(failed)} of {len(results)} checks")
        return 1
    print(f"selftest OK: {len(results)} checks passed")
    return 0


# ---------------------------------------------------------------- main

def print_findings(findings, case_count):
    for severity, batch, where, message in findings.lines:
        print(f"{severity} {batch} {where}: {message}")
    errors, warnings = findings.count("ERROR"), findings.count("WARN")
    status = "FAILED" if errors else "OK"
    print(f"{status}: {errors} errors, {warnings} warnings, {case_count} cases")
    return 1 if errors else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("batches", nargs="*", metavar="BATCH", help="batch files or folders of batch files")
    parser.add_argument("--config", metavar="FILE", help="checker configuration (JSON)")
    parser.add_argument("--written", action="store_true", help="also require tool ids and suite ids")
    parser.add_argument("--global", dest="global_mode", action="store_true",
                        help="check all batches together and write _foreign-rows.json")
    parser.add_argument("--selftest", action="store_true", help="run the built-in tests")
    args = parser.parse_args(argv)

    if args.selftest:
        return selftest()
    if not args.config or not args.batches:
        parser.error("give --config and at least one batch file")
    try:
        config = load_config(args.config)
        ctx = Context(config)
        files = batch_files(args.batches, config["files"])
        if not files:
            raise InputError("no batch files found")
        batches = [Batch(load_json(path), path) for path in files]
    except InputError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    findings, foreign = check_all(batches, ctx, args.written, args.global_mode)
    if args.global_mode:
        target = os.path.join(os.path.dirname(os.path.abspath(files[0])), "_foreign-rows.json")
        with open(target, "w", encoding="utf-8") as handle:
            json.dump(foreign, handle, indent=1, ensure_ascii=False)
            handle.write("\n")
    return print_findings(findings, sum(len(b.cases) for b in batches))


if __name__ == "__main__":
    sys.exit(main())
