"""All test inputs are synthetic and isolated from the working environment."""

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

import dotenv_gaps as gaps


class ParserTests(unittest.TestCase):
    def test_assignments(self):
        entries = gaps.parse(
            "# Header\n export PORT = 0\nDEBUG=false\nurl=https://x/?a=b#c\n"
        )
        self.assertEqual(
            entries,
            {
                "PORT": gaps.Entry(2, False),
                "DEBUG": gaps.Entry(3, False),
                "url": gaps.Entry(4, False),
            },
        )

    def test_empty_and_literal_hash(self):
        for raw in ["", "   ", " # pending", "''", '"  " # empty', '" \n  "']:
            with self.subTest(raw=raw):
                self.assertTrue(gaps.parse("KEY=" + raw)["KEY"].empty)
        for raw in ["#123", "'#'", '" # "', "0", "${OTHER}", "x # note"]:
            with self.subTest(raw=raw):
                self.assertFalse(gaps.parse("KEY=" + raw)["KEY"].empty)

    def test_multiline_and_escapes(self):
        text = r"""KEY="one \"two\"
NOT_A_KEY=hidden
three" # done
OTHER='it\'s here'
AFTER=ok"""
        entries = gaps.parse(text)
        self.assertEqual(list(entries), ["KEY", "OTHER", "AFTER"])
        self.assertEqual(entries["KEY"], gaps.Entry(1, False))
        self.assertEqual(entries["AFTER"], gaps.Entry(5, False))

    def test_duplicate_key_locations(self):
        with self.assertRaises(gaps.InvalidFile) as caught:
            gaps.parse("# Heading\nKEY=value\n\nexport KEY=other")
        self.assertEqual(
            caught.exception.problem, gaps.Problem("duplicate KEY (first on line 2)", 4)
        )

    def test_bad_syntax(self):
        for text in [
            "BROKEN",
            "=x",
            "A-B=x",
            "9A=x",
            "X='oops",
            'X="v" tail',
            "X='a\nb",
        ]:
            with self.subTest(text=text), self.assertRaises(gaps.InvalidFile):
                gaps.parse(text)


class CommandTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.template = self.write("template", "HOST=\nPORT=\nTOKEN=\n")
        self.good = self.write("good", "TOKEN=demo\nPORT=3000\nHOST=local\n")
        self.bad = self.write("bad", "HOST=local\nTOKEN=\nDEBUG=true\n")

    def write(self, name, content):
        path = self.root / name
        path.write_text(content, encoding="utf-8")
        return str(path)

    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = gaps.main(["-t", self.template, *args])
        return code, out.getvalue(), err.getvalue()

    def report(self, *args):
        code, out, err = self.run_cli("--json", *args)
        self.assertEqual(err, "")
        report = json.loads(out)
        self.assertEqual(report["status"], code)
        return report

    def test_default_paths_in_a_fresh_process(self):
        self.write(".env.example", "HOST=\nPORT=\nTOKEN=\n")
        self.write(".env", "HOST=local\nTOKEN=\nDEBUG=true\n")
        proc = subprocess.run(
            [sys.executable, str(Path(gaps.__file__).resolve())],
            cwd=self.root,
            text=True,
            capture_output=True,
        )
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(proc.stderr, "")
        self.assertEqual(
            proc.stdout,
            "FAIL  .env\n  missing  PORT\n  empty    TOKEN\n  extra    DEBUG\n",
        )

    def test_json_and_multiple_targets(self):
        data = self.report(self.bad, self.good)
        self.assertEqual(data["status"], 1)
        first, second = data["results"]
        self.assertEqual(
            first,
            {
                "path": self.bad,
                "missing": ["PORT"],
                "empty": ["TOKEN"],
                "extra": ["DEBUG"],
                "errors": [],
                "status": 1,
            },
        )
        self.assertEqual(second["status"], 0)

    def test_options(self):
        args = ("--optional", "PORT", self.bad)
        self.assertEqual(self.report(*args)["status"], 1)
        self.assertEqual(self.report(*args, "--allow-empty")["status"], 0)
        self.assertEqual(self.report(*args, "--allow-empty", "--strict")["status"], 1)
        self.assertEqual(self.report(*args, "--optional", "TOKEN")["status"], 0)
        self.assertEqual(self.report(*args, "--optional", "TYPO")["status"], 2)

    def test_environment_does_not_fill_in_missing_settings(self):
        with patch.dict(os.environ, {"PORT": "4000"}):
            self.assertEqual(self.report(self.bad)["results"][0]["missing"], ["PORT"])

    def test_sorting_and_case(self):
        path = self.write("lowercase", "host=local\nZ=10\nA=1\n")
        result = self.report(path)["results"][0]
        self.assertEqual(result["missing"], ["HOST", "PORT", "TOKEN"])
        self.assertEqual(result["extra"], ["A", "Z", "host"])

    def test_read_errors_do_not_hide_other_targets(self):
        broken = self.root / "encoding"
        broken.write_bytes(b"X=\xff")
        data = self.report(self.bad, str(self.root / "absent"), str(broken), self.good)
        self.assertEqual(data["status"], 2)
        self.assertEqual([item["status"] for item in data["results"]], [1, 2, 2, 0])

    def test_no_output_of_values_or_malformed_lines(self):
        marker = "do-not-log-123"
        self.template = self.write("template", "KEY=" + marker)
        for i, content in enumerate(
            [
                f"KEY={marker}",
                f"EXTRA={marker}",
                f"KEY={marker}\nKEY={marker}",
                f"KEY='{marker}",
                f"KEY='ok' {marker}",
                f"invalid {marker}",
                f'KEY="line\n{marker}\nend"',
                f"KEY={marker}\x00",
            ]
        ):
            target = self.write("sample", content)
            for flags in [(), ("--json",)]:
                with self.subTest(content=i, flags=flags):
                    code, out, err = self.run_cli(*flags, target)
                    self.assertNotIn(marker, out + err)
                    self.assertEqual(code, [0, 1, 2, 2, 2, 2, 0, 2][i])
            self.assertEqual(Path(target).read_text(encoding="utf-8"), content)

    def test_malformed_or_empty_template_stops_comparison(self):
        for content in ["", "# comment", "KEY=a\nKEY=b", "bad private-value"]:
            self.template = self.write("template", content)
            data = self.report(self.good)
            self.assertEqual(data["status"], 2)
            self.assertTrue(data["errors"])
            self.assertFalse(data["results"])
            code, out, err = self.run_cli(self.good)
            self.assertEqual(code, 2)
            self.assertEqual(out, "")
            self.assertNotIn("private-value", err)

    def test_bom_and_windows_newlines(self):
        path = self.root / "windows"
        path.write_bytes(b"\xef\xbb\xbfHOST=localhost\r\nPORT=0\r\nTOKEN=x\r\n")
        self.assertEqual(self.report(str(path))["status"], 0)

    def test_commands_are_treated_as_text(self):
        sentinel = self.root / "executed"
        path = self.write(
            "literal", f'HOST=$(touch "{sentinel}")\nTOKEN=${{UNKNOWN}}\nPORT=0'
        )
        self.assertEqual(self.report(path)["status"], 0)
        self.assertFalse(sentinel.exists())


if __name__ == "__main__":
    unittest.main()
