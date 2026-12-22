# dotenv-gaps

Find the settings you missed after pulling a teammate’s changes. Compare one or more `.env` files against `.env.example` in a single command. The report shows key names and file paths and leaves out values.

[![Tests](https://github.com/Khushav1512/dotenv-gaps/actions/workflows/tests.yml/badge.svg)](https://github.com/Khushav1512/dotenv-gaps/actions/workflows/tests.yml) · Python 3.9+ · No runtime dependencies · [MIT license](LICENSE)

```console
$ dotenv-gaps .env.local .env.staging
OK  .env.local
FAIL  .env.staging
  missing  PORT
  empty    TOKEN
  extra    DEBUG
```

Here, staging needs a port and a token. The extra `DEBUG` setting is informational unless you pass `--strict`.

## Try it

Clone the project and use the script directly. The demo runs in a temporary directory and uses only sample data.

```sh
git clone https://github.com/Khushav1512/dotenv-gaps.git
cd dotenv-gaps
demo=$(mktemp -d)
printf 'HOST=\nPORT=\nTOKEN=\n' > "$demo/template"
printf 'HOST=localhost\nTOKEN=\nDEBUG=true\n' > "$demo/staging"
python3 dotenv_gaps.py -t "$demo/template" "$demo/staging"
```

This example exits with code `1`. To fix the two gaps, try the following in the same shell.

```sh
printf 'HOST=localhost\nPORT=8000\nTOKEN=demo\n' > "$demo/staging"
python3 dotenv_gaps.py -t "$demo/template" "$demo/staging"
```

## Use in your project

Run `python3 -m pip install .` from this checkout inside a virtual environment. Then change to your project directory and run `dotenv-gaps`. You can also copy [dotenv_gaps.py](dotenv_gaps.py) and run it with Python directly.

| Command | What it checks |
| --- | --- |
| `dotenv-gaps` | Compares `.env` with `.env.example` |
| `dotenv-gaps -t config/sample .env.dev .env.prod` | Checks both files against one template |
| `dotenv-gaps --optional ANALYTICS_ID` | Allows this key to be absent or empty. Repeat for more keys |
| `dotenv-gaps --allow-empty` | Checks that required keys exist, even if their values are blank |
| `dotenv-gaps --strict` | Also fails if a target has keys outside the template |
| `dotenv-gaps --json .env.ci` | Writes a machine-readable report to standard output |

Template values are ignored. Each key is required by default, even when its example value is blank. To catch typos, every `--optional` key must appear in the template.

## Automation

Run the checker after your build creates its configuration. You can also compare two **placeholder-only** templates in a pull request without providing any credentials.

```sh
dotenv-gaps --strict --allow-empty -t .env.example deploy/staging.example
```

| Exit | Meaning |
| --- | --- |
| `0` | All checks passed under the selected flags |
| `1` | At least one target failed a check |
| `2` | An input was unreadable or invalid, a key was duplicated, or the arguments were invalid |

The highest code wins across targets. A bad template stops comparison. An invalid target gets its own error and the rest are still checked.

With `--json`, the top-level fields are `template`, `errors`, `results` and `status`. Each result contains `path`, `missing`, `empty`, `extra`, `errors` and `status`. Errors have a `reason` and a one-based `line` when available. Command-line syntax errors use the standard Python usage message on stderr.

## Parsing and privacy

- Use UTF-8 and case-sensitive keys matching `[A-Za-z_][A-Za-z0-9_]*`. Blank lines, comments, an optional `export` prefix, spaces around `=` and a UTF-8 BOM are supported.
- Single and double quotes can span lines. Whitespace-only values count as empty. `COLOR=#fff` has a value, while `COLOR= # pending` is empty.
- `0`, `false` and literal expressions like `${PORT}` count as present. There is no interpolation, command execution, environment fallback or validation of whether a credential works.
- Files are read locally and left unchanged. Reports include **paths and key names**, which may themselves be sensitive. Review them before sharing. Keep real environment files out of Git.

See [Contributing](CONTRIBUTING.md) for the test command and how to report a parsing issue.
