#!/usr/bin/env python3
"""Scan the staged git diff for secret material before a commit.

Run it inside the repository, after `git add` and before `git commit`. It reads
only what is staged, and of the diff only the added lines. It reports:

  ERROR  a value from a secrets file (--secrets-file, KEY=VALUE lines; values
         of 8 characters or more) found in an added line
  ERROR  token shapes: a three-part base64url token (JWT shape), "Bearer"
         followed by a long string, a private-key header, a long hex or base64
         value assigned to a name containing password, secret, token or key
  ERROR  a staged file whose name looks like a secrets file
         (secrets*, *.env, *.pem, *.key)
  WARN   a staged symbolic link, and one that points to an absolute path

It never prints a secret: only the file, the line number and the kind of
finding, which for a secrets-file value is the KEY NAME.

--allow REGEX waives known false positives (repeatable). The regex is searched
in the finding's description "<file>:<line>: <kind>" and, for token shapes,
also in the matched text. Waived findings are printed as WAIVED. Example:
--allow 'value of \\w+_USERNAME' waives login names kept in the secrets file.

Usage:
  scan_staged.py --secrets-file ~/.config/my-e2e/secrets.env
  scan_staged.py --repo path/to/repo --allow 'Bearer fake-'
  scan_staged.py --selftest

Exit codes: 0 clean (warnings allowed), 1 at least one finding, 2 usage error
(not a git repository, secrets file unreadable).
"""
import argparse
import fnmatch
import os
import re
import subprocess
import sys

MIN_SECRET_LENGTH = 8
SECRET_FILE_NAMES = ("secrets*", "*.env", "*.pem", "*.key")
SECRET_LINE = re.compile(r"""^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_.-]*)\s*=\s*(?:"([^"]*)"|'([^']*)'|(.*?))\s*$""")
TOKEN_SHAPES = [
    ("three-part base64url token", re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}")),
    ("bearer token", re.compile(r"\bBearer\s+[A-Za-z0-9._~+/=-]{20,}")),
    ("private key", re.compile(r"-----BEGIN (?:[A-Z]+ )*PRIVATE KEY(?: BLOCK)?-----")),
]
ASSIGNED_SECRET = re.compile(
    r"""(?i)\b([\w.-]*(?:password|passwd|secret|token|key)[\w.-]*)["']?\s*[:=]\s*["']?([A-Za-z0-9+/=_-]{16,})""")
HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")


# ---------------------------------------------------------------- reading

def read_secret_values(path):
    """KEY -> value for every KEY=VALUE line of the file whose value is long enough to compare."""
    with open(path, encoding="utf-8") as handle:
        return parse_secret_lines(handle)


def parse_secret_lines(lines):
    values = {}
    for line in lines:
        match = SECRET_LINE.match(line)
        if not match:
            continue
        value = next(group for group in match.groups()[1:] if group is not None)
        if len(value) >= MIN_SECRET_LENGTH:
            values[match.group(1)] = value
    return values


def added_lines(diff):
    """Yield (path, line number, text) for every added line of a unified diff with -U0."""
    path, number = None, 0
    for line in diff.splitlines():
        if line.startswith("+++ "):
            target = line[4:]
            path = None if target == "/dev/null" else target[2:] if target.startswith("b/") else target
        elif line.startswith("@@"):
            match = HUNK.match(line)
            number = int(match.group(1)) if match else 0
        elif line.startswith("+") and path is not None:
            yield path, number, line[1:]
            number += 1


def staged_entries(raw):
    """Parse `git diff --cached --raw -z --no-renames`: yield (new mode, new blob, status, path)."""
    fields = raw.split("\0")
    index = 0
    while index + 1 < len(fields) and fields[index].startswith(":"):
        _, new_mode, _, new_blob, status = fields[index][1:].split(" ")
        yield new_mode, new_blob, status, fields[index + 1]
        index += 2


# ---------------------------------------------------------------- findings

def scan_lines(lines, secrets):
    """Yield (severity, path, line, kind, matched text or None) for every added line."""
    for path, number, text in lines:
        for key, value in secrets.items():
            if value in text:
                yield "ERROR", path, number, f"value of {key}", None
        for kind, pattern in TOKEN_SHAPES:
            for match in pattern.finditer(text):
                yield "ERROR", path, number, kind, match.group(0)
        for match in ASSIGNED_SECRET.finditer(text):
            if looks_random(match.group(2)):
                yield "ERROR", path, number, f"long value assigned to {match.group(1)}", match.group(0)


def looks_random(value):
    """Hex of 16+ characters, or 20+ base64 characters mixing letters and digits."""
    if re.fullmatch(r"[0-9a-fA-F]{16,}", value):
        return True
    return len(value) >= 20 and re.search(r"\d", value) and re.search(r"[A-Za-z]", value)


def scan_entries(entries, read_blob):
    """Yield findings for secret-like file names and symbolic links."""
    for mode, blob, status, path in entries:
        if status == "D":
            continue
        name = os.path.basename(path)
        if any(fnmatch.fnmatch(name, pattern) for pattern in SECRET_FILE_NAMES):
            yield "ERROR", path, 0, "file name looks like a secrets file", None
        if mode == "120000":
            target = read_blob(blob)
            kind = "symbolic link to an absolute path" if target.startswith("/") else "symbolic link"
            yield "WARN", path, 0, kind, None


def apply_allow(findings, allow):
    """Turn findings matched by an --allow regex into WAIVED ones."""
    for severity, path, line, kind, matched in findings:
        where = f"{path}:{line}: {kind}"
        waived = any(rx.search(where) or (matched and rx.search(matched)) for rx in allow)
        yield ("WAIVED" if waived else severity), where


# ---------------------------------------------------------------- git

def git(repo, *args):
    result = subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or f"git {' '.join(args)} failed")
    return result.stdout


def scan_repository(repo, secrets, allow):
    try:
        git(repo, "rev-parse", "--is-inside-work-tree")
    except RuntimeError:
        raise RuntimeError(f"{repo} is not inside a git work tree") from None
    diff = git(repo, "diff", "--cached", "--no-color", "--no-ext-diff", "--no-renames", "-U0")
    raw = git(repo, "diff", "--cached", "--raw", "-z", "--no-renames", "--no-abbrev")
    lines = list(added_lines(diff))
    findings = list(scan_lines(lines, secrets))
    findings += scan_entries(staged_entries(raw), lambda blob: git(repo, "cat-file", "-p", blob))
    files = len({path for path, _, _ in lines})
    return list(apply_allow(findings, allow)), len(lines), files


def report(results, line_count, file_count):
    for severity, where in results:
        print(f"{severity} {where}")
    errors = sum(1 for severity, _ in results if severity == "ERROR")
    warnings = sum(1 for severity, _ in results if severity == "WARN")
    status = "FAILED" if errors else "OK"
    print(f"{status}: {errors} findings, {warnings} warnings ({line_count} added lines in {file_count} files)")
    return 1 if errors else 0


# ---------------------------------------------------------------- selftest

# The fake values are assembled at run time, so that no scanner (this one included) flags this file itself.
_BEARER = "Bea" + "rer " + "abcdefghijklmnopqrstuvwxyz" + "012345"
_HEX = "9f8e7d6c5b4a3928" + "1706f5e4d3c2b1a0"
_JWT = ".".join(["eyJhbGciOiJIUzI1NiJ9", "eyJzdWIiOiJ0ZXN0In0", "c2lnbmF0dXJlLXRlc3Q"])
_KEY_HEADER = "-----BEGIN OPENSSH " + "PRIVATE KEY-----"

SAMPLE_DIFF = f"""diff --git a/notes.txt b/notes.txt
--- /dev/null
+++ b/notes.txt
@@ -0,0 +1,3 @@
+plain text
+the admin pass is Correct-Horse-42 here
+auth: {_BEARER}
diff --git a/conf.yml b/conf.yml
--- a/conf.yml
+++ b/conf.yml
@@ -10,0 +11,2 @@
+api_key: "{_HEX}"
+primary_key: "customerReferenceNumber"
@@ -20 +22 @@
+token = {_JWT}
diff --git a/old.txt b/old.txt
--- a/old.txt
+++ /dev/null
@@ -1 +0,0 @@
-removed Correct-Horse-42
"""


def selftest():
    checks = []

    def check(name, condition):
        checks.append((name, bool(condition)))

    lines = list(added_lines(SAMPLE_DIFF))
    check("added lines and numbers", [(p, n) for p, n, _ in lines] ==
          [("notes.txt", 1), ("notes.txt", 2), ("notes.txt", 3), ("conf.yml", 11), ("conf.yml", 12), ("conf.yml", 22)])
    found = list(scan_lines(lines, {"ADMIN_PASSWORD": "Correct-Horse-42", "SHORT": "abc"}))
    kinds = [(p, n, k) for _, p, n, k, _ in found]
    check("secret value by key name", ("notes.txt", 2, "value of ADMIN_PASSWORD") in kinds)
    check("bearer", ("notes.txt", 3, "bearer token") in kinds)
    check("hex assigned to a key name", ("conf.yml", 11, "long value assigned to api_key") in kinds)
    check("plain words are not a secret", not any(n == 12 for _, n, _ in kinds))
    check("jwt shape", ("conf.yml", 22, "three-part base64url token") in kinds)
    check("removed lines ignored", all(p != "old.txt" for p, _, _ in kinds))
    check("no value in output", all("Correct-Horse" not in k for _, _, k in kinds))
    check("private key header", list(scan_lines([("k", 1, _KEY_HEADER)], {})))
    raw = ":000000 100644 " + "0" * 40 + " " + "1" * 40 + " A\0config/secrets.json\0" \
          ":000000 120000 " + "0" * 40 + " " + "2" * 40 + " A\0link\0" \
          ":100644 000000 " + "3" * 40 + " " + "0" * 40 + " D\0old.pem\0"
    entries = list(scan_entries(staged_entries(raw), lambda blob: "/etc/target"))
    check("secret file name", ("ERROR", "config/secrets.json", 0, "file name looks like a secrets file", None) in entries)
    check("absolute symlink warned", ("WARN", "link", 0, "symbolic link to an absolute path", None) in entries)
    check("deleted file ignored", all(e[1] != "old.pem" for e in entries))
    waived = list(apply_allow(found, [re.compile("Bearer abc")]))
    check("allow waives by matched text", ("WAIVED", "notes.txt:3: bearer token") in waived)
    waived = list(apply_allow(found, [re.compile("value of ADMIN_")]))
    check("allow waives by key name", ("WAIVED", "notes.txt:2: value of ADMIN_PASSWORD") in waived)
    parsed = parse_secret_lines(['export A_KEY="longvalue1"', "B='longvalue2'", "C=short",
                                 "# D=commented-out", "E = spaced-value "])
    check("secret line parsing", parsed == {"A_KEY": "longvalue1", "B": "longvalue2", "E": "spaced-value"})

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
    parser.add_argument("--repo", default=".", help="the git repository (default: the current directory)")
    parser.add_argument("--secrets-file", action="append", default=[], metavar="FILE",
                        help="KEY=VALUE file whose values must not be committed (repeatable)")
    parser.add_argument("--allow", action="append", default=[], metavar="REGEX",
                        help="waive findings matching REGEX (repeatable)")
    parser.add_argument("--selftest", action="store_true", help="run the built-in tests")
    args = parser.parse_args(argv)

    if args.selftest:
        return selftest()
    try:
        allow = [re.compile(rx) for rx in args.allow]
    except re.error as error:
        parser.error(f"--allow: {error}")
    secrets = {}
    for path in args.secrets_file:
        try:
            secrets.update(read_secret_values(os.path.expanduser(path)))
        except (OSError, UnicodeDecodeError) as error:
            print(f"error: cannot read secrets file {path}: {error.__class__.__name__}", file=sys.stderr)
            return 2
    try:
        results, line_count, file_count = scan_repository(args.repo, secrets, allow)
    except (RuntimeError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    return report(results, line_count, file_count)


if __name__ == "__main__":
    sys.exit(main())
