#!/usr/bin/env python3
"""Resolve run-day-relative date rules: the reference resolver for seeds and tests.

Test data never carries calendar dates. Every date is a rule relative to the
run day, so a run on any day hits the same kind of days. This script is the
reference reading of those rules: a harness written in another language can
compare its own resolver with this one (--table), and a seed or case file can
be checked before a run (--check).

Rules (n is a whole number, the run day is the day the run starts):
  D, D+n, D-n          the run day plus / minus n days
  W, W+n, W-n          the Monday of the run day's ISO week plus / minus n weeks
  W+n.tue              that week's Tuesday (mon tue wed thu fri sat sun)
  M, M+n, M-n          the first day of the run day's month plus / minus n months
  M+n.dd               day dd of that month (an error when the month has no such day)
  M+n.last             the last day of that month

Usage:
  date_rules.py --run-day 2027-02-03 D+1 W+1.tue M+1.last
      prints one line per rule: rule <TAB> date <TAB> weekday
  date_rules.py --run-day 2027-02-03 --table rules.txt
      the same for every rule in the file (one per line; blank lines and # comments skipped)
  date_rules.py --run-day 2027-02-03 --check rules.txt [--window 30:90] [--span 365]
      checks every rule: ERROR when it is invalid or falls outside the window
      (DAYS_BACK:DAYS_AHEAD around the run day), WARN when it falls on a weekend
      or before the run day. --span N checks the run day and the N-1 days after
      it, so a rule that breaks only on some run days (M+1.29, M+1.31) is found.
  date_rules.py --selftest

As a module:
  from date_rules import resolve
  resolve("W+1.fri", date(2027, 2, 3))  ->  date(2027, 2, 12)

--run-day defaults to today. Exit codes: 0 fine, 1 a rule is invalid (or a
--check error), 2 usage error.
"""
import argparse
import calendar
import re
import sys
from datetime import date, timedelta

WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
RULE = re.compile(r"^(?P<kind>[DWM])(?P<offset>[+-]\d{1,4})?(?:\.(?P<suffix>[a-z]{3}|\d{1,2}|last))?$")


class RuleError(ValueError):
    """A rule that cannot be read."""


class MissingDayError(RuleError):
    """A valid rule that names a day its month does not have (M+1.31 in a 30-day month)."""


def resolve(rule, run_day):
    """Return the date of `rule` for `run_day` (a datetime.date)."""
    match = RULE.match(rule.strip())
    if not match:
        raise RuleError(f"{rule!r} is not a rule (D±n, W±n[.mon..sun], M±n[.dd|.last])")
    kind, suffix = match["kind"], match["suffix"]
    offset = int(match["offset"] or 0)
    if kind == "D":
        if suffix:
            raise RuleError(f"{rule!r}: a D rule takes no suffix")
        return run_day + timedelta(days=offset)
    if kind == "W":
        return _week_day(rule, run_day, offset, suffix)
    return _month_day(rule, run_day, offset, suffix)


def _week_day(rule, run_day, offset, suffix):
    monday = run_day - timedelta(days=run_day.weekday()) + timedelta(weeks=offset)
    if suffix is None:
        return monday
    if suffix not in WEEKDAYS:
        raise RuleError(f"{rule!r}: a W rule takes a weekday suffix (mon..sun)")
    return monday + timedelta(days=WEEKDAYS.index(suffix))


def _month_day(rule, run_day, offset, suffix):
    months = run_day.year * 12 + (run_day.month - 1) + offset
    year, month = divmod(months, 12)
    month += 1
    last = calendar.monthrange(year, month)[1]
    if suffix is None:
        return date(year, month, 1)
    if suffix == "last":
        return date(year, month, last)
    if not suffix.isdigit():
        raise RuleError(f"{rule!r}: an M rule takes .dd or .last")
    day = int(suffix)
    if not 1 <= day <= last:
        raise MissingDayError(f"{rule!r}: {year}-{month:02d} has no day {day} (run day {run_day})")
    return date(year, month, day)


def weekday_name(day):
    return day.strftime("%a")


def parse_day(text):
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a day YYYY-MM-DD") from None


def parse_window(text):
    match = re.fullmatch(r"(\d+):(\d+)", text)
    if not match:
        raise argparse.ArgumentTypeError(f"{text!r} is not DAYS_BACK:DAYS_AHEAD")
    return int(match[1]), int(match[2])


def read_rules(path):
    with open(path, encoding="utf-8") as handle:
        lines = [line.strip() for line in handle]
    return [line for line in lines if line and not line.startswith("#")]


def print_table(rules, run_day):
    """Print rule / date / weekday; return the number of invalid rules."""
    invalid = 0
    for rule in rules:
        try:
            day = resolve(rule, run_day)
            print(f"{rule}\t{day.isoformat()}\t{weekday_name(day)}")
        except RuleError as error:
            invalid += 1
            print(f"{rule}\tERROR\t{error}")
    return invalid


def check_rules(rules, first_run_day, span, window):
    """Check every rule on `span` run days; print findings; return the error count."""
    errors = warnings = 0
    for rule in rules:
        findings = {}  # message -> (severity, count, first run day)
        for offset in range(span):
            run_day = first_run_day + timedelta(days=offset)
            for severity, message in _rule_findings(rule, run_day, window):
                _, count, first = findings.get(message, (severity, 0, run_day))
                findings[message] = (severity, count + 1, first)
        for message, (severity, count, first) in findings.items():
            where = f" on {count} of {span} run days, first {first}" if span > 1 else ""
            print(f"{severity} {rule}: {message}{where}")
            if severity == "ERROR":
                errors += 1
            else:
                warnings += 1
    status = "FAILED" if errors else "OK"
    print(f"{status}: {errors} errors, {warnings} warnings, {len(rules)} rules")
    return errors


def _rule_findings(rule, run_day, window):
    try:
        day = resolve(rule, run_day)
    except MissingDayError:
        return [("ERROR", "points to a day its month does not have")]
    except RuleError as error:
        return [("ERROR", str(error))]
    found = []
    delta = (day - run_day).days
    if window and not -window[0] <= delta <= window[1]:
        found.append(("ERROR", f"falls outside the window -{window[0]}..+{window[1]} days"))
    if day.weekday() >= 5:
        found.append(("WARN", "falls on a weekend"))
    if delta < 0:
        found.append(("WARN", "falls before the run day"))
    return found


def selftest():
    cases = [
        # run day, rule, expected date (None = RuleError)
        ("2027-01-31", "M+1.last", "2027-02-28"),   # month end into a 28-day February
        ("2027-01-31", "M+1.28", "2027-02-28"),
        ("2027-01-15", "M+1.29", None),             # 2027 is not a leap year
        ("2027-01-15", "M+1.31", None),
        ("2028-01-15", "M+1.29", "2028-02-29"),     # 2028 is
        ("2027-03-31", "M-1.last", "2027-02-28"),
        ("2027-04-30", "M+1.31", "2027-05-31"),
        ("2027-05-31", "M+1.31", None),             # June has 30 days
        ("2026-12-31", "D+1", "2027-01-01"),        # year change
        ("2027-01-01", "D-1", "2026-12-31"),
        ("2026-12-15", "M+1", "2027-01-01"),
        ("2027-01-15", "M-1", "2026-12-01"),
        ("2026-11-20", "M+14.last", "2028-01-31"),
        ("2027-01-01", "W", "2026-12-28"),          # ISO week 53 of 2026 runs into 2027
        ("2027-01-03", "W", "2026-12-28"),          # its Sunday still belongs to it
        ("2027-01-04", "W", "2027-01-04"),          # week 1 of 2027 starts here
        ("2026-12-31", "W+1.tue", "2027-01-05"),
        ("2027-01-02", "W-1.sun", "2026-12-27"),
        ("2027-02-03", "D", "2027-02-03"),
        ("2027-02-03", "M", "2027-02-01"),
        ("2027-02-03", "M.15", "2027-02-15"),
        ("2027-02-03", "D.mon", None),
        ("2027-02-03", "W.32", None),
        ("2027-02-03", "M.fri", None),
        ("2027-02-03", "X+1", None),
        ("2027-02-03", "D+", None),
    ]
    # a run day on every weekday: W and W.sun stay in the same week, D is the day itself
    for offset in range(7):
        run_day = (date(2027, 2, 1) + timedelta(days=offset)).isoformat()
        cases += [(run_day, "W", "2027-02-01"), (run_day, "W.sun", "2027-02-07"),
                  (run_day, "W+1.wed", "2027-02-10"), (run_day, "D", run_day)]
    failed = 0
    for run_day, rule, expected in cases:
        try:
            got = resolve(rule, date.fromisoformat(run_day)).isoformat()
        except RuleError:
            got = None
        if got != expected:
            failed += 1
            print(f"FAIL run day {run_day} rule {rule}: expected {expected}, got {got}")
    if failed:
        print(f"selftest FAILED: {failed} of {len(cases)} checks")
        return 1
    print(f"selftest OK: {len(cases)} checks passed")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("rules", nargs="*", metavar="RULE", help="rules to resolve")
    parser.add_argument("--run-day", type=parse_day, default=date.today(), help="the run day, YYYY-MM-DD (default: today)")
    parser.add_argument("--table", metavar="FILE", help="resolve every rule in FILE")
    parser.add_argument("--check", metavar="FILE", help="check every rule in FILE")
    parser.add_argument("--window", type=parse_window, metavar="DAYS_BACK:DAYS_AHEAD",
                        help="with --check: the days around the run day a rule may resolve to")
    parser.add_argument("--span", type=int, default=1, metavar="N",
                        help="with --check: check N consecutive run days from --run-day (default 1)")
    parser.add_argument("--selftest", action="store_true", help="run the built-in tests")
    args = parser.parse_args(argv)

    if args.selftest:
        return selftest()
    modes = [bool(args.rules), bool(args.table), bool(args.check)]
    if sum(modes) != 1:
        parser.error("give RULEs, --table FILE or --check FILE (exactly one of them)")
    if args.span < 1:
        parser.error("--span must be at least 1")
    try:
        if args.check:
            return 1 if check_rules(read_rules(args.check), args.run_day, args.span, args.window) else 0
        rules = read_rules(args.table) if args.table else args.rules
    except OSError as error:
        parser.error(str(error))
    return 1 if print_table(rules, args.run_day) else 0


if __name__ == "__main__":
    sys.exit(main())
