# NowTempMail for GitHub Actions

Create a disposable email inbox in your workflow and read the verification code
that lands in it. Codes are extracted server-side, so there is no regex and no
mail parsing.

```yaml
- uses: nowtempmail/nowtempmail-action@v1
  id: inbox
  with:
    api-key: ${{ secrets.NTM_API_KEY }}

- run: ./sign-up.sh ${{ steps.inbox.outputs.address }}

- uses: nowtempmail/nowtempmail-action/code@v1
  id: otp
  with:
    api-key: ${{ secrets.NTM_API_KEY }}
    address: ${{ steps.inbox.outputs.address }}

- run: ./confirm.sh ${{ steps.otp.outputs.code }}
```

Get a key at <https://nowtempmail.com/developers> and store it as a repository
secret. The free tier is 50 mailboxes a day — read [Quota](#quota) before
putting this in a matrix.

---

## Examples

### Sign-up gate on every PR

```yaml
name: E2E
on: pull_request

jobs:
  signup:
    runs-on: ubuntu-latest
    # Fork PRs get no repository secrets. Without this the job fails with an
    # empty key on every external contribution.
    if: github.event.pull_request.head.repo.full_name == github.repository
    steps:
      - uses: actions/checkout@v5

      - uses: nowtempmail/nowtempmail-action@v1
        id: inbox
        with:
          api-key: ${{ secrets.NTM_API_KEY }}
          wait-for-code: false

      - name: Sign up with the disposable address
        run: npm run e2e -- --email "${{ steps.inbox.outputs.address }}"

      - uses: nowtempmail/nowtempmail-action/code@v1
        id: otp
        with:
          api-key: ${{ secrets.NTM_API_KEY }}
          address: ${{ steps.inbox.outputs.address }}
          from: noreply@staging.example.com
          timeout-seconds: 120

      - name: Confirm the account
        run: npm run e2e:confirm -- --code "${{ steps.otp.outputs.code }}"
```

### Deploy, then wait for what the deploy triggered

```yaml
- uses: nowtempmail/nowtempmail-action@v1
  id: inbox
  with:
    api-key: ${{ secrets.NTM_API_KEY }}
    ttl-seconds: 1800

- name: Deploy to staging
  run: ./deploy.sh

- name: Trigger a transactional email
  run: curl -fsS -X POST "$STAGING/api/invite" -d "email=${{ steps.inbox.outputs.address }}"

- uses: nowtempmail/nowtempmail-action/code@v1
  with:
    api-key: ${{ secrets.NTM_API_KEY }}
    address: ${{ steps.inbox.outputs.address }}
    subject: "You have been invited"
    timeout-seconds: 180
```

### A matrix — provision once, not per leg

**This is the pattern to copy.** Creating a mailbox is the only thing that
spends daily quota and deleting one does **not** refund it, so a twelve-leg
matrix that provisions per leg spends twelve of the free tier's fifty *per run*.
Four runs in a day and the fifth fails — with a failure that looks like this
action is broken.

```yaml
jobs:
  inbox:
    runs-on: ubuntu-latest
    outputs:
      address: ${{ steps.inbox.outputs.address }}
    steps:
      - uses: nowtempmail/nowtempmail-action@v1
        id: inbox
        with:
          api-key: ${{ secrets.NTM_API_KEY }}
          ttl-seconds: 7200      # long enough to outlive the slowest leg

  test:
    needs: inbox
    strategy:
      matrix:
        browser: [chromium, firefox, webkit]
        shard: [1, 2, 3, 4]
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v5
      - run: npm run e2e -- --email "${{ needs.inbox.outputs.address }}"
```

One mailbox, twelve legs. Because the legs share an address, **disambiguate on
content** rather than on address — pass `from` or `subject` to the `code` action
so one leg does not consume another's mail.

### A reusable workflow

```yaml
# .github/workflows/otp-check.yml
on:
  workflow_call:
    inputs:
      endpoint: { required: true, type: string }
    secrets:
      ntm-key: { required: true }

jobs:
  check:
    runs-on: ubuntu-latest
    steps:
      - uses: nowtempmail/nowtempmail-action@v1
        id: inbox
        with:
          api-key: ${{ secrets.ntm-key }}
      - run: curl -fsS -X POST "${{ inputs.endpoint }}" -d "email=${{ steps.inbox.outputs.address }}"
      - uses: nowtempmail/nowtempmail-action/code@v1
        with:
          api-key: ${{ secrets.ntm-key }}
          address: ${{ steps.inbox.outputs.address }}
```

---

## Inputs

### `nowtempmail/nowtempmail-action@v1` — provision an inbox

| Input | Default | |
|---|---|---|
| `api-key` | — | **Required.** Use a secret. |
| `address` | — | A specific local part instead of a random one. Requires a paid plan. |
| `domain` | — | Pick a domain from the live rotation. Never plan-gated. |
| `ttl-seconds` | `3600` | 300 to your plan's maximum. See [why not 24 hours](#why-the-ttl-defaults-to-one-hour). |
| `wait-for-code` | `false` | Create and wait in one step. |
| `from` / `subject` | — | Filters. Only meaningful with `wait-for-code`. |
| `timeout-seconds` | `60` | How long `wait-for-code` waits. |
| `mask-code` | `true` | See [Security](#security). |
| `base-url` | production | For a staging API. |
| `cli-version` | pinned | Escape hatch. Off the supported path. |

**Outputs:** `address`, `domain`, `expires-at`, `mailboxes-remaining-today`,
and `code` when `wait-for-code` was set.

### `nowtempmail/nowtempmail-action/code@v1` — wait for a code

| Input | Default | |
|---|---|---|
| `api-key` | — | **Required.** |
| `address` | — | **Required.** From the provisioning step. |
| `from` / `subject` | — | Filters. Use them when two steps expect mail close together. |
| `timeout-seconds` | `60` | |
| `mask-code` | `true` | |
| `base-url` / `cli-version` | | As above. |

**Output:** `code`.

---

## Quota

| | |
|---|---|
| Spends daily quota | Provisioning an inbox — nothing else |
| Refunded when the mailbox expires or is deleted | **No.** Never. |
| Free tier | 50 mailboxes/day |
| How much is left | The `mailboxes-remaining-today` output, on every provision |

The action writes a `::warning::` when fewer than five remain. If you see it in
a matrix build, you want the [provision-once pattern](#a-matrix--provision-once-not-per-leg).

---

## Security

**The code is masked before it becomes an output.** `::add-mask::` runs before
anything is written to `$GITHUB_OUTPUT`, because masking afterwards is too late
— the value is already in the log. An Actions log on a public repository is
world-readable and indexed.

Set `mask-code: false` only while actively debugging.

**The address is not masked.** You need it in the log to debug anything, and it
is useless to anyone without your API key.

**The code never reaches the step summary.** The run page is readable by anyone
with repository access, so the summary carries the address, the expiry and the
remaining quota — and, when a code arrived, only the fact that it did.

**The key never appears in argv.** It reaches the CLI through the step's
environment, because argv is visible in process listings on a shared runner.

### Fork pull requests

GitHub does not expose repository secrets to a `pull_request` from a fork. That
is by design, and it is the most common reason this action fails. The action
says so explicitly rather than surfacing a bare 401. Either gate the job:

```yaml
if: github.event.pull_request.head.repo.full_name == github.repository
```

or use `pull_request_target` — deliberately, understanding that it runs with
write-scoped secrets against a fork's code.

---

## Notes on the design

### Why the TTL defaults to one hour

The API's own default is 24 hours. For CI that is wrong in both directions: a
job finishes in minutes, and a 24-hour mailbox keeps a live, reachable address
in existence long after the run that made it. One hour covers any plausible job,
including a slow matrix leg and a manual re-run.

An out-of-range value is rejected rather than clamped, and the rejection tells
you your plan's ceiling.

### Exit codes

The underlying CLI distinguishes four outcomes and this action maps each to its
own annotation, because `Process completed with exit code 4` tells nobody
anything:

| | |
|---|---|
| The wait elapsed | *"No verification code arrived… the mailbox exists and the wait ran to completion, so this usually means the application under test did not send the mail."* |
| The key was rejected | Named as such, with the fork note. |
| Anything else | The CLI's own stderr, which already carries the problem code and the request id — the value support asks for. |

### Why a composite action

It runs `npx nowtempmail@<pinned>`. A JavaScript action would be faster at
runtime but needs a bundled `dist/` committed to this repository; a Docker
action costs 20–40 seconds of image pull on every job forever. The composite
costs about 5–10 seconds of npx cold start, which is noise beside a step that
then waits up to two minutes for mail.

The CLI version is pinned rather than floating: `@v1` must be reproducible, and
resolving `latest` at runtime means a workflow that passed yesterday can fail
today because the SDK released overnight.

### Self-hosted runners

The action needs Node, which every GitHub-hosted runner already has. On a
self-hosted runner without it, add `actions/setup-node` first — the action says
so rather than letting `npx: command not found` surface.

### Using this from inside your tests instead

If your tests are already JavaScript or Python, the SDK is a better fit than
this action: it gives you filtering, retries and per-test isolation inside the
test process, where the assertions are.

- JavaScript / TypeScript — [`nowtempmail`](https://www.npmjs.com/package/nowtempmail), with Playwright fixtures
- Python — [`pytest-nowtempmail`](https://pypi.org/project/pytest-nowtempmail/)

This action is for workflow-level plumbing: getting an address into a shell
step, a deploy script, or a job that is not written in either language.

---

MIT licensed. Issues at <https://nowtempmail.userjot.com>.
