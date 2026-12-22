"""Compare dotenv files by key without evaluating or reporting their values."""

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Sequence, Tuple

__version__ = "0.1.0"
ASSIGNMENT = re.compile(r"[ \t]*(?:export[ \t]+)?([A-Za-z_][A-Za-z0-9_]*)[ \t]*=")


@dataclass(frozen=True)
class Entry:
    line: int
    empty: bool


@dataclass(frozen=True)
class Problem:
    reason: str
    line: Optional[int] = None


@dataclass
class Result:
    path: str
    missing: List[str] = field(default_factory=list)
    empty: List[str] = field(default_factory=list)
    extra: List[str] = field(default_factory=list)
    errors: List[Problem] = field(default_factory=list)
    status: int = 0


class InvalidFile(Exception):
    def __init__(self, reason: str, line: Optional[int] = None):
        super().__init__(reason)
        self.problem = Problem(reason, line)


def quoted_end(line: str, quote: str) -> Optional[int]:
    """Locate a closing quote, respecting escapes without decoding them."""
    index = 0
    while index < len(line):
        if line[index] == quote:
            return index
        index += 2 if line[index] == "\\" else 1
    return None


def quoted_empty(value: str, number: int, lines: Iterator[Tuple[int, str]]) -> bool:
    """Consume a quoted value, including continuation lines that look like keys."""
    quote, part = value[0], value[1:]
    empty = True
    while True:
        end = quoted_end(part, quote)
        if end is not None:
            rest = part[end + 1 :].lstrip()
            if rest and not rest.startswith("#"):
                raise InvalidFile("unexpected text after closing quote", number)
            return empty and not part[:end].strip()
        empty = empty and not part.strip()
        following = next(lines, None)
        if following is None:
            raise InvalidFile("unterminated quoted value", number)
        _, part = following


def parse(text: str) -> Dict[str, Entry]:
    """Return only key names and metadata. Never interpret shell expressions."""
    entries: Dict[str, Entry] = {}
    lines = iter(enumerate(text.split("\n"), 1))
    for number, line in lines:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        match = ASSIGNMENT.match(line)
        if not match:
            raise InvalidFile("expected KEY=value", number)
        key = match.group(1)
        if key in entries:
            raise InvalidFile(
                f"duplicate {key} (first on line {entries[key].line})", number
            )

        raw = line[match.end() :]
        value = raw.lstrip()
        if value.startswith(("'", '"')):
            empty = quoted_empty(value, number, lines)
        else:
            # A leading hash after whitespace starts an inline comment.
            empty = not value or (raw[0].isspace() and value.startswith("#"))
        entries[key] = Entry(number, empty)
    return entries


def read_file(path: str) -> Dict[str, Entry]:
    try:
        text = Path(path).read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        raise InvalidFile("expected a UTF-8 file") from None
    except FileNotFoundError:
        raise InvalidFile("file not found") from None
    except OSError:
        raise InvalidFile("cannot read file") from None
    if "\x00" in text:
        raise InvalidFile("unexpected NUL character")
    return parse(text)


def check(path: str, expected: Dict[str, Entry], options: argparse.Namespace) -> Result:
    try:
        actual = read_file(path)
    except InvalidFile as exc:
        return Result(path, errors=[exc.problem], status=2)

    required = expected.keys() - set(options.optional)
    missing = sorted(required - actual.keys())
    empty = sorted(key for key in required & actual.keys() if actual[key].empty)
    extra = sorted(actual.keys() - expected.keys())
    failed = (
        bool(missing)
        or (bool(empty) and not options.allow_empty)
        or (bool(extra) and options.strict)
    )
    return Result(path, missing, empty, extra, status=int(failed))


def describe(result: Result) -> str:
    # Escape control characters in paths before writing to a terminal.
    path = json.dumps(result.path, ensure_ascii=True)[1:-1]
    label = ("OK", "FAIL", "ERROR")[result.status]
    lines = [f"{label}  {path}"]
    for problem in result.errors:
        where = f"line {problem.line}  " if problem.line else ""
        lines.append(f"  {where}{problem.reason}")
    for group in ("missing", "empty", "extra"):
        keys = getattr(result, group)
        if keys:
            lines.append(f"  {group:<9}{', '.join(keys)}")
    return "\n".join(lines)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="dotenv-gaps",
        description=__doc__,
        epilog="Exit codes: 0 passed, 1 configuration gaps, 2 invalid input.",
    )
    parser.add_argument(
        "files", nargs="*", metavar="FILE", help="targets (default .env)"
    )
    parser.add_argument(
        "-t",
        "--template",
        default=".env.example",
        help="reference file (default .env.example)",
    )
    parser.add_argument("--strict", action="store_true", help="fail on extra keys too")
    parser.add_argument(
        "--allow-empty", action="store_true", help="report empty values without failing"
    )
    parser.add_argument(
        "--optional",
        action="append",
        default=[],
        metavar="KEY",
        help="allow this template key to be absent or empty (repeatable)",
    )
    parser.add_argument("--json", action="store_true", help="print one JSON report")
    parser.add_argument(
        "--version", action="version", version=f"%(prog)s {__version__}"
    )
    options = parser.parse_intermixed_args(argv)

    results = []
    errors = []
    try:
        expected = read_file(options.template)
        if not expected:
            raise InvalidFile("template contains no assignments")
        if set(options.optional) - expected.keys():
            raise InvalidFile("an --optional key is absent from the template")
        results = [check(path, expected, options) for path in options.files or [".env"]]
    except InvalidFile as exc:
        errors.append(exc.problem)

    status = max((result.status for result in results), default=2)
    if options.json:
        print(
            json.dumps(
                {
                    "template": options.template,
                    "errors": [asdict(problem) for problem in errors],
                    "results": [asdict(result) for result in results],
                    "status": status,
                },
                indent=2,
            )
        )
    elif errors:
        print(
            describe(Result(options.template, errors=errors, status=2)), file=sys.stderr
        )
    else:
        print("\n".join(map(describe, results)))
    return status


if __name__ == "__main__":
    sys.exit(main())
