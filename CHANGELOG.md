# Changelog

All notable changes to this action are documented here.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

`@v1` is a moving tag that always points at the newest `v1.x.y`. Pin to it and
you get fixes without editing your workflow; pin to an exact `v1.2.3` if you
would rather not.

## [Unreleased]

## [1.0.0] - 2026-08-26

First release. Two composite actions wrapping the `nowtempmail` CLI.

### Added

- **`nowtempmail/nowtempmail-action@v1`** — provision a disposable inbox.
  Outputs `address`, `domain`, `expires-at` and `mailboxes-remaining-today`,
  plus `code` when `wait-for-code` is set.
- **`nowtempmail/nowtempmail-action/code@v1`** — wait for a verification code on
  an address you already have, for the common case where a deploy or a test run
  sits between provisioning and waiting.
- **Exit-code mapping.** The CLI distinguishes four outcomes; each gets its own
  annotation. A wait that elapses says the mailbox exists and the wait completed,
  so the application under test probably did not send the mail — rather than
  `Process completed with exit code 4`.
- **`::add-mask::` before the output is written.** Masking afterwards is too
  late; the value is already in the log. Opt out with `mask-code: false`.
- **An empty-key guard that explains the fork-`pull_request` case**, which is the
  most common reason an action taking a secret fails.
- **A Node-presence guard** naming `actions/setup-node`, for self-hosted runners.
- **A quota warning** below five mailboxes remaining, pointing at the
  provision-once matrix pattern in the README.

### Notes

- `ttl-seconds` defaults to **3600**, not the API's 86400. A CI job finishes in
  minutes, and a 24-hour mailbox keeps a live reachable address in existence long
  after the run that made it.
- The CLI version is pinned inside `action.yml` rather than floating. `@v1` has
  to be reproducible: resolving `latest` at runtime means a workflow that passed
  yesterday can fail today because the SDK released overnight.
- Requires `nowtempmail` **0.1.3** or newer, which is what emits the `quota`
  block in `new --json` and reads `NTM_USER_AGENT_SUFFIX`. The pin ships at
  **0.1.4** — identical code to 0.1.3, with the development toolchain's
  advisories cleared.

[Unreleased]: https://github.com/nowtempmail/nowtempmail-action/compare/v1.0.0...HEAD
[1.0.0]: https://github.com/nowtempmail/nowtempmail-action/releases/tag/v1.0.0
