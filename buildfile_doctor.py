#!/usr/bin/env python3
"""Check a QNX OS image buildfile (mkifs .build format) for common mistakes.

Runs on a Linux host with Python 3 only. It parses the buildfile grammar,
reports errors and warnings with line numbers, and prints a summary of the
image the buildfile describes. Exit codes: 0 = no errors, 1 = errors found,
2 = the buildfile could not be read.
"""

import argparse
import json
import os
import re
import sys

ATTRIBUTE_BLOCK = re.compile(r"\[([^\]]*)\]")
NUMERIC_LIMITS = {"uid": 65535, "gid": 65535}


class Issue:
    def __init__(self, line, severity, code, message):
        self.line = line
        self.severity = severity
        self.code = code
        self.message = message

    def as_dict(self):
        return {
            "line": self.line,
            "severity": self.severity,
            "code": self.code,
            "message": self.message,
        }


class Entry:
    def __init__(self, line, target, source, attributes):
        self.line = line
        self.target = target
        self.source = source
        self.attributes = attributes


def strip_comment(line):
    # In buildfiles a # starts a comment at the start of a line or after blanks.
    for index, char in enumerate(line):
        if char == "#" and (index == 0 or line[index - 1] in " \t"):
            return line[:index]
    return line


def logical_lines(text):
    """Yield (line_number, text) with backslash continuations joined."""
    pending = None
    start = 0
    for number, raw in enumerate(text.splitlines(), start=1):
        line = strip_comment(raw).rstrip()
        if pending is None:
            pending = line
            start = number
        else:
            pending += line.lstrip()
        if pending.endswith("\\"):
            pending = pending[:-1]
            continue
        yield start, pending
        pending = None
    if pending is not None:
        yield start, pending


def parse_attributes(block_text):
    """Split one [...] block into a dict; bare words map to True."""
    attributes = {}
    for token in re.split(r"[\s,]+", block_text.strip()):
        if not token:
            continue
        if "=" in token:
            key, value = token.split("=", 1)
            attributes[key] = value
        else:
            attributes[token] = True
    return attributes


def check_attributes(attributes, line_number, issues):
    for key, limit in NUMERIC_LIMITS.items():
        if key not in attributes:
            continue
        value = attributes[key]
        try:
            number = int(str(value), 10)
        except ValueError:
            number = -1
        if number < 0 or number > limit:
            issues.append(Issue(line_number, "error", "E005",
                                f"{key}={value} is not an integer in 0..{limit}"))
    if "perms" in attributes:
        value = str(attributes["perms"])
        try:
            perms = int(value, 8)
        except ValueError:
            perms = -1
        if perms < 0 or perms > 0o7777 or not re.fullmatch(r"[0-7]+", value):
            issues.append(Issue(line_number, "error", "E004",
                                f"perms={value} is not a valid octal mode (0000..7777)"))


def analyze(text, source_root=None):
    """Parse buildfile text and return (entries, script_count, issues)."""
    entries = []
    issues = []
    seen_targets = {}
    block_open_line = None
    block_is_script = False
    script_count = 0

    for number, raw in logical_lines(text):
        line = raw.strip()
        if block_open_line is not None:
            if line == "}":
                if block_is_script:
                    script_count += 1
                block_open_line = None
            continue
        if not line:
            continue

        attributes = {}
        rest = line
        while rest.startswith("["):
            match = ATTRIBUTE_BLOCK.match(rest)
            if not match:
                issues.append(Issue(number, "error", "E001",
                                    "unterminated attribute block"))
                rest = ""
                break
            attributes.update(parse_attributes(match.group(1)))
            rest = rest[match.end():].lstrip()
        check_attributes(attributes, number, issues)
        if not rest:
            continue

        if rest.startswith("+script"):
            tail = rest[len("+script"):].strip()
            if tail.startswith("="):
                tail = tail[1:].strip()
            if tail == "{":
                block_open_line = number
                block_is_script = True
            else:
                issues.append(Issue(number, "error", "E001",
                                    "+script must be followed by '= {'"))
            continue
        if rest == "}":
            issues.append(Issue(number, "error", "E006",
                                "'}' closes a block that was never opened"))
            continue

        if "=" in rest:
            target, source = rest.split("=", 1)
            target, source = target.strip(), source.strip()
        else:
            target, source = rest.strip(), ""
        if source == "{":
            # Inline content block, as used by .bootstrap: lines up to '}' are data.
            block_open_line = number
            block_is_script = False
            source = ""
        if not target:
            issues.append(Issue(number, "error", "E001", "file line has no target path"))
            continue
        if not target.startswith("/") and not target.startswith("."):
            issues.append(Issue(number, "error", "E003",
                                f"target {target!r} is not an absolute path in the image"))
        if target in seen_targets:
            issues.append(Issue(number, "error", "E002",
                                f"duplicate target {target!r} (first defined on line {seen_targets[target]})"))
        else:
            seen_targets[target] = number
        entries.append(Entry(number, target, source, attributes))

    if block_open_line is not None:
        issues.append(Issue(block_open_line, "error", "E006",
                            "block opened here is never closed with '}'"))

    if not any(os.path.basename(entry.target).startswith("procnto") for entry in entries):
        issues.append(Issue(0, "warning", "W001",
                            "no procnto binary in the image; a QNX image cannot boot without the kernel"))

    if source_root is not None:
        for entry in entries:
            if not entry.source:
                continue
            candidate = entry.source
            if not os.path.isabs(candidate):
                candidate = os.path.join(source_root, candidate)
            if not os.path.exists(candidate):
                issues.append(Issue(entry.line, "warning", "W002",
                                    f"source {entry.source!r} for {entry.target} not found on disk"))

    return entries, script_count, issues


def summarize(entries, script_count, issues, source_root=None):
    total_bytes = 0
    sized = 0
    for entry in entries:
        if not entry.source:
            continue
        candidate = entry.source
        if source_root is not None and not os.path.isabs(candidate):
            candidate = os.path.join(source_root, candidate)
        if os.path.isfile(candidate):
            total_bytes += os.path.getsize(candidate)
            sized += 1
    return {
        "files": len(entries),
        "scripts": script_count,
        "sources_found": sized,
        "source_bytes": total_bytes,
        "errors": sum(1 for issue in issues if issue.severity == "error"),
        "warnings": sum(1 for issue in issues if issue.severity == "warning"),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Check a QNX mkifs buildfile for common mistakes.")
    parser.add_argument("buildfile", help="path to the .build file")
    parser.add_argument("--root", default=None,
                        help="directory that relative source paths resolve against "
                             "(default: the buildfile's directory)")
    parser.add_argument("--no-source-check", action="store_true",
                        help="do not warn about source files missing on disk")
    parser.add_argument("--json", action="store_true", help="print a JSON report")
    args = parser.parse_args(argv)

    try:
        with open(args.buildfile, "r", encoding="utf-8") as handle:
            text = handle.read()
    except OSError as error:
        print(f"cannot read {args.buildfile}: {error}", file=sys.stderr)
        return 2

    root = args.root
    if root is None and not args.no_source_check:
        root = os.path.dirname(os.path.abspath(args.buildfile))
    if args.no_source_check:
        root = None

    entries, script_count, issues = analyze(text, source_root=root)
    summary = summarize(entries, script_count, issues, source_root=root)

    if args.json:
        report = {
            "buildfile": args.buildfile,
            "summary": summary,
            "issues": [issue.as_dict() for issue in issues],
            "entries": [
                {"line": entry.line, "target": entry.target, "source": entry.source}
                for entry in entries
            ],
        }
        print(json.dumps(report, indent=2))
    else:
        for issue in issues:
            where = f"line {issue.line}" if issue.line else "file"
            print(f"{where}: {issue.severity} {issue.code}: {issue.message}")
        print(f"{summary['files']} files, {summary['scripts']} script block(s), "
              f"{summary['source_bytes']} bytes of sources found, "
              f"{summary['errors']} error(s), {summary['warnings']} warning(s)")

    return 1 if summary["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
