#!/usr/bin/env python
"""Prove the shell escaping in action.yml holds against hostile values.

    python action/test/escaping.py

Every value the provisioning step turns into a shell variable comes from the
API -- an address, a domain, a subject. The step writes them as **single-quoted**
shell assignments and sources the file, and the escaping of ``'`` as ``'\\''`` is
the entire security property of that: a double-quoted shell string still expands
``$``, backticks and backslashes, so a value containing ``$HOME`` would be
interpolated and a crafted one could run a command.

This feeds the escaper values designed to break out and asserts that each one
round-trips verbatim, and that none of them executed anything.

It is a small script rather than a test framework because it has to run the real
bash from the real ``action.yml``, and reading that file is most of the work.
"""

from __future__ import annotations

import json
import os
import pathlib
import subprocess
import tempfile

import yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
DEFAULT_BASH = "C:/Program Files/Git/bin/bash.exe" if os.name == "nt" else "/bin/bash"

#: Values chosen for the shell metacharacter each one exercises.
HOSTILE = [
    "plain@example.com",
    "it's@example.com",  # the quote the escaping is about
    "$(touch PWNED_SUBSHELL)@x.com",  # command substitution
    "`touch PWNED_BACKTICK`@x.com",  # legacy command substitution
    "$HOME@example.com",  # variable expansion
    "a';touch PWNED_BREAKOUT;'@x.com",  # closing the quote to inject a command
    'has"double@x.com',
    "back\\slash@x.com",
    "new\nline@x.com",
    "semi;colon@x.com",
    "amp&ersand@x.com",
    "pipe|char@x.com",
    ">redirect@x.com",
]

MARKERS = ["PWNED_SUBSHELL", "PWNED_BACKTICK", "PWNED_BREAKOUT"]


def extract_escaper() -> str:
    """The `vars_file=` ... `rm -f` block, straight out of action.yml."""
    doc = yaml.safe_load((ROOT / "action" / "action.yml").read_text(encoding="utf-8"))
    step = doc["runs"]["steps"][-1]["run"]
    start = step.index('vars_file="$(mktemp)"')
    end = step.index('rm -f "${vars_file}"') + len('rm -f "${vars_file}"')
    return step[start:end]


def main() -> int:
    snippet = extract_escaper()
    bash = os.environ.get("NTM_BASH", DEFAULT_BASH)
    failures: list[str] = []

    with tempfile.TemporaryDirectory() as workdir:
        work = pathlib.Path(workdir)
        for marker in MARKERS:
            (work / marker).unlink(missing_ok=True)

        for value in HOSTILE:
            payload = json.dumps(
                {
                    "address": value,
                    "domain": "d",
                    "expiresAt": "e",
                    "quota": {"mailboxesRemainingToday": 7},
                    "code": "",
                }
            )
            script = work / "probe.sh"
            with open(script, "w", encoding="utf-8", newline="") as handle:
                handle.write('set -u\nout="$NTM_TEST_JSON"\n' + snippet + '\nprintf "%s" "$address"\n')

            result = subprocess.run(
                [bash, str(script)],
                env={**os.environ, "NTM_TEST_JSON": payload},
                capture_output=True,
                text=True,
                cwd=str(work),
            )
            got = result.stdout
            ok = got == value
            if not ok:
                failures.append(f"{value!r} came back as {got!r}  {result.stderr[:160]}")
            print(f"  {'OK ' if ok else 'BAD'}  {value!r:38} -> {got!r}")

        print()
        for marker in MARKERS:
            if (work / marker).exists():
                failures.append(f"{marker} was EXECUTED -- the escaping does not hold")
                print(f"  !!! {marker} executed")

    print()
    if failures:
        print(f"{len(failures)} FAILURE(S):")
        for failure in failures:
            print("  -", failure)
        return 1
    print("every hostile value round-tripped verbatim, and nothing executed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
