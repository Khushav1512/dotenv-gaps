# Contributing to dotenv-gaps

Run the tests from the repository root with Python 3.9 or newer.

```sh
python3 -m unittest -v
```

For a parser bug, open an [issue](https://github.com/Khushav1512/dotenv-gaps/issues) with the Python version, a minimal **invented** template and target, the flags used, and the expected and actual result. Replace sensitive key names and paths as well as values. Never attach an actual environment file.

For a change, add a regression test in `test_dotenv_gaps.py` and run the suite. Keep the CLI usable as a single file with only the standard library. When changing diagnostics, test text and JSON output with a recognizable dummy value so a leak would fail the test.

The parser tracks line numbers and emptiness. Preserve that boundary when adding syntax. Document behavior changes in the README, especially changes affecting CI exit codes.
