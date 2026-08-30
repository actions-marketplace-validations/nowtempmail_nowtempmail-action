# Security

## Reporting

Email **security@nowtempmail.com** or open a private advisory on this
repository. Please do not open a public issue for a vulnerability.

Include what you did, what happened, and what you expected. A workflow snippet
that reproduces it is the most useful thing you can send.

## What this action does with your key

- It reaches the CLI through the **step's environment**, never as a command-line
  argument. Argv is visible in process listings, which matters on a shared or
  self-hosted runner.
- It is passed to `nowtempmail` and nowhere else. The action writes no config
  file and caches nothing.
- It is never echoed, never written to `$GITHUB_OUTPUT`, and never written to
  the step summary.

If a key is exposed, revoke it at <https://nowtempmail.com/developers>. Keys are
independent, so revoking one does not affect the others.

## What this action does with verification codes

**Codes are masked before they become outputs.** `::add-mask::` runs before
anything is written to `$GITHUB_OUTPUT`, because masking afterwards is too late
— by then the value is already in the log. An Actions log on a public repository
is world-readable and indexed by search engines.

`mask-code: false` opts out. Use it only while actively debugging, and not on a
public repository.

**Codes never reach the step summary.** The run page is readable by anyone with
repository access; the summary carries the address, the expiry, the remaining
quota, and — when a code arrived — only the fact that it did.

**Addresses are deliberately not masked.** You need the address in the log to
debug anything, and it is useless to anyone without your API key.

## Values that come from the API

The address, domain and expiry are turned into shell variables. They are written
as **single-quoted** assignments with `'` escaped as `'\''`, then sourced. A
double-quoted shell string still expands `$`, backticks and backslashes, so that
escaping is the whole security property of the step — and
[`test/escaping.py`](test/escaping.py) exists to keep it that way: it feeds the
escaper values designed to break out and asserts each round-trips verbatim with
nothing executed.

## Fork pull requests

GitHub does not expose repository secrets to a `pull_request` from a fork. This
is by design and it is the most common reason this action fails; the action says
so rather than surfacing a bare 401.

If you reach for `pull_request_target` to work around it, understand what you
are doing: that event runs with write-scoped secrets in the context of the base
repository, against code from the fork. Prefer gating the job:

```yaml
if: github.event.pull_request.head.repo.full_name == github.repository
```

## Supply chain

- The `nowtempmail` CLI version is **pinned to an exact version** inside
  `action.yml`, not a range. A workflow pinned to `@v1` therefore cannot change
  behaviour because the SDK published overnight.
- Bumping that pin is a release of this action, with a changelog entry.
- This repository contains no bundled JavaScript. It is a composite action, so
  every line it runs is readable in `action.yml` — there is no `dist/` to audit.

## Supported versions

Security fixes land on the newest `1.x`, and `@v1` moves to it. There is no
back-porting to older majors; if a major bump becomes necessary, this file will
say what is supported.
