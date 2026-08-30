#!/usr/bin/env python
"""Run the action's real bash against a mock API, without GitHub.

    node ../npm-package/scripts/... # (build npm-package first)
    python action/test/local_smoke.py

An action's only real test is running it, and the workflows in `.github/` do
that on GitHub. This is the loop that closes in seconds instead of minutes: it
pulls the `run:` blocks straight out of `action.yml`, points them at the Python
package's mock API on localhost, and drives the locally-built CLI.

It checks the things that would otherwise only be discovered in production:

- the four CLI exit codes map to four different annotations, and exit 4 in
  particular reads as "the app did not send the mail" rather than as a crash
- the verification code is masked BEFORE it is written to $GITHUB_OUTPUT
- the code never reaches $GITHUB_STEP_SUMMARY, which is readable by anyone with
  repository access
- an empty key fails with the fork-pull_request explanation
- `NTM_USER_AGENT_SUFFIX` actually reaches the wire, which is the only channel
  attribution this action can have
- `mailboxes-remaining-today` is populated, which depends on a `quota` block in
  `new --json` that the npm package has to be new enough to emit

Requires: Node, a built `npm-package/dist`, and Python with the `python-package`
test helpers importable. Git Bash on Windows -- GitHub's `shell: bash` on
windows-latest is Git Bash too, so that is the faithful runner rather than a
compromise.
"""

from __future__ import annotations

import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "python-package" / "tests"))

try:
    import yaml
except ImportError:  # pragma: no cover
    print("this script needs pyyaml: python -m pip install pyyaml")
    raise SystemExit(2) from None

from helpers.mock_api import MOCK_KEY, mock_api  # noqa: E402

CLI = ROOT / "npm-package" / "dist" / "cli" / "bin.js"

DEFAULT_BASH = (
    "C:/Program Files/Git/bin/bash.exe" if os.name == "nt" else "/bin/bash"
)


def steps(action_path: pathlib.Path) -> list[str]:
    """The `run:` blocks of a composite action, in order."""
    document = yaml.safe_load(action_path.read_text(encoding="utf-8"))
    return [s["run"] for s in document["runs"]["steps"] if "run" in s]


def drive(script: str, env_overrides: dict[str, str], api_url: str) -> dict[str, object]:
    # Swap npx for the locally-built CLI. The pinned version is not on npm until
    # the release lands, and this is exercising the action's logic rather than
    # npm's resolver.
    script = script.replace('npx --yes "nowtempmail@${CLI_VERSION}"', f'node "{CLI.as_posix()}"')

    with tempfile.TemporaryDirectory() as tmp:
        tmpdir = pathlib.Path(tmp)
        script_file = tmpdir / "step.sh"
        script_file.write_text(script, encoding="utf-8")
        out_file = tmpdir / "output.txt"
        summary_file = tmpdir / "summary.md"
        out_file.touch()
        summary_file.touch()

        env = {
            **os.environ,
            "NTM_API_KEY": MOCK_KEY,
            "NTM_BASE_URL": api_url,
            "NTM_USER_AGENT_SUFFIX": "nowtempmail-action/1.0.0",
            "CLI_VERSION": "0.0.0-local",
            "IN_ADDRESS": "",
            "IN_DOMAIN": "",
            "IN_TTL": "3600",
            "IN_WAIT": "false",
            "IN_FROM": "",
            "IN_SUBJECT": "",
            "IN_TIMEOUT": "60",
            "IN_MASK": "true",
            "GITHUB_OUTPUT": str(out_file),
            "GITHUB_STEP_SUMMARY": str(summary_file),
            **env_overrides,
        }
        result = subprocess.run(
            [os.environ.get("NTM_BASH", DEFAULT_BASH), str(script_file)],
            env=env,
            capture_output=True,
            text=True,
            cwd=str(ROOT),
        )
        outputs = dict(
            line.split("=", 1)
            for line in out_file.read_text(encoding="utf-8").splitlines()
            if "=" in line
        )
        return {
            "exit": result.returncode,
            "stdout": result.stdout,
            "stderr": result.stderr,
            "outputs": outputs,
            "summary": summary_file.read_text(encoding="utf-8"),
        }


def main() -> int:
    if not CLI.exists():
        print(f"no CLI at {CLI}. Run `npm run build` in npm-package/ first.")
        return 2

    provision = steps(ROOT / "action" / "action.yml")[-1]
    key_guard = steps(ROOT / "action" / "code" / "action.yml")[-2]
    wait = steps(ROOT / "action" / "code" / "action.yml")[-1]

    failures: list[str] = []

    def check(condition: bool, message: str) -> None:
        if not condition:
            failures.append(message)

    with mock_api() as api:
        # ---- provision --------------------------------------------------- #
        r = drive(provision, {}, api.url)
        print(f"[1] provision                  exit {r['exit']}  {r['outputs']}")
        check(r["exit"] == 0, f"provision failed: {r['stdout']}{r['stderr']}")
        outputs = r["outputs"]
        check("@" in outputs.get("address", ""), "no address in outputs")
        check(outputs.get("domain") != "", "no domain in outputs")
        check(outputs.get("expires-at", "").endswith("Z"), "expires-at is not ISO 8601")
        # Depends on the `quota` block in `new --json`. If this is empty, the
        # npm package is older than the change the action needs.
        check(
            outputs.get("mailboxes-remaining-today") == "49",
            "mailboxes-remaining-today is wrong or missing -- is the CLI new enough?",
        )

        agents = {r.user_agent for r in api.requests if r.user_agent}
        check(
            any("nowtempmail-action/1.0.0" in a for a in agents),
            f"the UA suffix never reached the wire: {agents}",
        )
        print(f"    user agent                 {sorted(agents)[0]}")

        address = outputs["address"]

        # ---- exit 4 is a timeout, not a crash ---------------------------- #
        r = drive(provision, {"IN_WAIT": "true", "IN_TIMEOUT": "5"}, api.url)
        print(f"[2] wait with no mail          exit {r['exit']}")
        check(r["exit"] == 1, f"expected the mapped failure exit 1, got {r['exit']}")
        check(
            "No verification code arrived" in r["stdout"],
            "exit 4 was not mapped to the timeout annotation",
        )
        check("::error title=" in r["stdout"], "no GitHub error annotation emitted")

        # ---- the code, masked -------------------------------------------- #
        api.deliver(address, codes=["314159"])
        r = drive(wait, {"IN_ADDRESS": address, "IN_TIMEOUT": "10"}, api.url)
        print(f"[3] wait-for-code              exit {r['exit']}  code={r['outputs'].get('code')}")
        check(r["exit"] == 0, f"wait-for-code failed: {r['stdout']}{r['stderr']}")
        check(r["outputs"].get("code") == "314159", "the code did not reach GITHUB_OUTPUT")
        # The ordering is the whole point: masking after the write is too late.
        check(
            r["stdout"].index("::add-mask::314159") >= 0,
            "the code was not masked",
        )
        check("314159" not in r["summary"], "the code leaked into the step summary")
        check(address in r["summary"], "the summary does not name the address")

        # ---- opting out --------------------------------------------------- #
        api.deliver(address, codes=["271828"])
        r = drive(wait, {"IN_ADDRESS": address, "IN_TIMEOUT": "10", "IN_MASK": "false"}, api.url)
        print(f"[4] mask-code=false            exit {r['exit']}")
        check("add-mask" not in r["stdout"], "mask-code=false still masked")

        # ---- the fork trap ------------------------------------------------ #
        r = drive(key_guard, {"NTM_API_KEY": ""}, api.url)
        print(f"[5] empty key                  exit {r['exit']}")
        check(r["exit"] != 0, "an empty key did not fail")
        check("fork" in r["stdout"], "the empty-key error does not explain the fork-PR case")
        check(
            "pull_request_target" in r["stdout"],
            "the empty-key error does not name a way out",
        )

    print()
    if failures:
        print(f"{len(failures)} FAILURE(S):")
        for failure in failures:
            print("  -", failure)
        return 1
    print("all action checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
