---
name: final-review-bot
description: Run final-review-bot on the active PR or related PR set in this Flux instance. Use when the user says "flux, run the final-review-bot", "run final-review-bot", asks for a final ADR-0002 LaunchDarkly/E2E evidence review, or asks to review PRs against an ADR standard (for example GetDutchie/loyalty-marketing-policies standards/adrs.json). Clones the pinned GitHub repository and builds its Rust CLI with Cargo when this instance has no verified installation. Saves a compact explanation, independent Decisions API findings, live journal and linked evidence report.
---

# Final review of this instance's active PRs

Run one source-grounded review of the **verified active PR set**, not every open PR owned by the user. Produce inspectable private artifacts. This is a source review, **not test execution or merge approval**.

An explicit **run** request authorizes one live invocation under the cost policy below, after unpaid planning. Authoring/installing this skill, asking about it, or requesting a plan/dry run does **not** authorize paid generation. Do not perform a live smoke test during installation.

## 1. Establish scope and model

1. Start with PR URLs explicitly associated with the **current task** in the available conversation/task metadata. Do not treat every historical URL as active. Never mine session files, private chat databases, other instances or an account-wide PR search.
2. Call Flux's `list_workspace_repos` tool for this instance (Pida: `vape_list_workspace_repos`). It reports actual paths, branches and candidate PRs. Its PR metadata can be cached: verify the selected candidates through `gh`. Repository presence, dirtiness, a feature branch or an OPEN PR alone does not prove current-task membership. Exclude unrelated tooling/state/research checkouts and old merged/closed work.
3. If the current working directory is a checkout, verify its git root, remote and branch; use its associated PR as a candidate, not a workspace-root assumption. Include task-explicit nested worktrees that the top-level listing missed, after `git -C <path> rev-parse --show-toplevel` verification. Do not recursively scan the whole HOME directory.
4. For each selected canonical PR, verify fresh metadata:

```bash
gh pr view <NUMBER> -R <OWNER/REPO> \
  --json url,state,isDraft,headRefOid,headRefName,baseRefName,headRepository,headRepositoryOwner
```

Require OPEN state and an immutable 40-character head SHA. Keep drafts visibly marked; they are not approved. For a branch-associated candidate, confirm the remote/fork association and head, not just a matching branch name. Stop for a missing or ambiguous association. Compare local HEAD/status with the PR: **uncommitted/unpushed work is excluded by default**. Ask whether to review the pushed snapshot—or overlay uncommitted local edits with explicit `--local-dir [OWNER/REPO=]PATH`—if that differs from the user's apparent intent; never push local changes as part of this skill.

5. Briefly show `repo#number · head · draft status · why in scope`. If the current task does not determine the set, ask **one selection question** before proceeding. No candidates means report that no verified active PR was found, not a successful review.
6. Preserve an explicitly selected OpenRouter explanation model. Otherwise use `FINAL_REVIEW_MODEL`, then `PI_MODEL` only when `PI_PROVIDER=openrouter`. If none resolves to an explicit OpenRouter `provider/model` ID, ask which model to use. Do not translate native-provider model IDs, silently choose a cheaper model or change providers. The bundled workflows grade via OpenRouter's Decisions API (`POST /api/alpha/decisions`) using `google/gemini-decision-1` (drop-in compatible with `typesafe/jev-1.14` when allowlisted); do not silently substitute a judge model.

The default workflow needs read access to its pinned ADR 0002; the ADR-standard mode (section 3a) instead needs a local standard JSON and no private rubric fetch. A permission/auth failure is a blocker, not authorization to find alternate credentials, weaken the rubric or copy private policy text into GitHub. Use managed `gh` authentication. Never print tokens or request that a key be pasted into chat.

## 2. Pinned CLI — clone and install with Rust

**Do not assume the bot is already installed in this Flux instance.** Installing the Library skill installs instructions, not the executable. On first use, Flux may need to clone `mazzdevs/final-review-bot`, check out the pinned commit and build/install the CLI locally with Rust/Cargo before reviewing any PRs.

The bootstrap below performs that setup: `gh repo clone`, pinned checkout, then `cargo build --release --locked`. It installs the compiled executable into this instance's private cache and runs it by its full path; no global `cargo install` or PATH change is required. Reuse an existing installation only after its source and binary checks pass. A normal run request includes this clone/build setup with existing Rust; do not require the user to clone or compile manually. If Rust/Cargo is missing, ask for permission to install the toolchain before proceeding.

Public source: https://github.com/mazzdevs/final-review-bot

**Pinned implementation: `3e25ae2106a4dd073e88d35f67030f9f99e2ef5c`** (`main`, PR #7: OpenRouter Decisions API grading with `google/gemini-decision-1`, `--standard`, `--local-dir`, optional `not_applicable_when`, budget up to $1.00; CI run `48888834238` passed). Do not follow `latest`, switch pins or trust a global binary just because `--version` matches.

Use existing Rust 1.89+, `gh`, Git, `curl`, GNU `timeout` and `sha256sum`. No new crates beyond the pinned Cargo.lock, toolchain installs, dependencies or global installation. If prerequisites are missing, ask rather than installing them; for Rust, ask permission, then use user-level rustup (`~/.cargo`, no sudo) and `. ~/.cargo/env` in each shell. Use the instance's existing Rust/Bolt environment if available.

The following is a **single standalone Bash invocation**, not a function to call inside `if`/`||` (which can suppress `errexit`). A fresh private cache is built from verified source with credentials removed from the build environment. An unexpected, dirty, partial, busy or hash-mismatched cache stops; do not reset/delete it automatically.

```bash
set -euo pipefail
umask 077
BOT_COMMIT=3e25ae2106a4dd073e88d35f67030f9f99e2ef5c
CACHE="$HOME/.cache/final-review-bot/$BOT_COMMIT"
SOURCE="$CACHE/source"
FRB="$CACHE/build/release/final-review-bot"
for tool in gh git cargo rustc curl timeout sha256sum; do command -v "$tool" >/dev/null; done
for path in "$HOME/.cache" "$HOME/.cache/final-review-bot" "$CACHE" "$SOURCE" "$CACHE/build" "$CACHE/build/release"; do test ! -L "$path"; done
mkdir -p "$CACHE"
chmod 700 "$HOME/.cache/final-review-bot" "$CACHE"
SETUP_LOCK="$CACHE/setup.lock"
mkdir "$SETUP_LOCK"
trap 'rmdir "$SETUP_LOCK"' EXIT
test ! -L "$SOURCE"
if test ! -e "$SOURCE"; then
  gh repo clone mazzdevs/final-review-bot "$SOURCE" -- --no-checkout --quiet >&2
  git -C "$SOURCE" fetch --no-tags origin "$BOT_COMMIT" >&2
  git -C "$SOURCE" checkout --detach "$BOT_COMMIT" >&2
fi
ORIGIN=$(git -C "$SOURCE" remote get-url origin)
case "$ORIGIN" in
  https://github.com/mazzdevs/final-review-bot|https://github.com/mazzdevs/final-review-bot.git) ;;
  *) printf '%s\n' 'Unexpected source remote; stopping.' >&2; exit 1 ;;
esac
HEAD=$(git -C "$SOURCE" rev-parse --verify HEAD)
test "$HEAD" = "$BOT_COMMIT"
STATUS=$(git -C "$SOURCE" status --porcelain --untracked-files=all)
test -z "$STATUS"
test ! -L "$FRB"
test ! -L "$CACHE/binary.sha256"
if test -e "$FRB" || test -e "$CACHE/binary.sha256"; then
  test -x "$FRB" && test -f "$CACHE/binary.sha256"
  EXPECTED=$(<"$CACHE/binary.sha256")
  [[ "$EXPECTED" =~ ^[0-9a-f]{64}$ ]]
  ACTUAL=$(sha256sum "$FRB")
  test "${ACTUAL%% *}" = "$EXPECTED"
else
  test ! -e "$CACHE/build"
  env -i HOME="$HOME" PATH="$PATH" \
    RUSTC="${RUSTC:-$(command -v rustc)}" \
    RUSTUP_HOME="${RUSTUP_HOME:-$HOME/.rustup}" \
    CARGO_HOME="${CARGO_HOME:-$HOME/.cargo}" \
    CARGO_TARGET_DIR="$CACHE/build" \
    cargo build --release --locked --manifest-path "$SOURCE/Cargo.toml" >&2
  test -x "$FRB" && test ! -L "$FRB"
  ACTUAL=$(sha256sum "$FRB")
  printf '%s\n' "${ACTUAL%% *}" > "$CACHE/binary.sha256"
fi
printf 'Verified CLI: %s\n' "$FRB"
"$FRB" --help
rmdir "$SETUP_LOCK"
trap - EXIT
```

Shell state does **not** persist between tool calls. Re-execute this exact setup block at the start of each shell that plans or reviews; a valid cache is checked without rebuilding. Keep the verified binary path, argument array and run-parent path in that same shell. A failed status command is not a clean tree. Do not rely on an old `FRB` variable after failed setup. Cached hashes detect accidental changes, not a hostile same-user/root process; this is not a sandbox.

## 3. Unpaid plan for the complete set

Use the bundled schema-v2 workflow: one explanation, then one Decisions API judge call, `--max-calls 2`, `--budget-usd 0.49`. Do not use evaluation fixtures, expected verdicts, score labels or named historical ADR examples as model inputs.

Inspect selected **pinned source** to identify relevant unchanged browser fixtures, LD injection helpers, shared form/dirty/Save/navigation behavior and legacy-OFF tests. Add necessary complete files with repeated `--context-path 'OWNER/REPO::relative/path'`. Unscoped paths apply to every repo. Do not silently omit required context to fit the price limit, include credential files or execute the reviewed code/tests. Missing supplied evidence is not repository-wide absence.

Create a private run parent beneath `$HOME/.local/state/final-review-bot/runs/` (0700 directories, 0600 files). For example, use `mktemp -d` **for the parent**, then let the CLI create its nonexistent `plan` and `review` child directories. Save selected canonical URLs/heads, model, workflow hash and context choices as private `selection.json`.

Construct an argument array, never an evaluated command string. One `--expect-head` per `--pr`, in the same order. Example shape, replacing placeholders from verified metadata:

```bash
ARGS=(run --pr 'example-org/frontend#123' --expect-head '<40-CHAR-HEAD>'
  --pr 'example-org/backend#456' --expect-head '<40-CHAR-HEAD>'
  --context-path 'example-org/frontend::e2e/fixtures/flags.ts'
  --summary-model '<PROVIDER/MODEL>' --budget-usd 0.49 --max-calls 2)
```

After same-shell CLI verification, run the unpaid plan with the model key removed:

```bash
env -u OPENROUTER_API_KEY timeout --kill-after=10s 1200s \
  "${FRB:?verify the pinned CLI in this shell}" "${ARGS[@]}" \
  --dry-run --out-dir "${RUN_PARENT:?}/plan"
```

Inspect `plan/report.json` and `plan/cost-plan.json`: require `planned`, zero model calls, two planned calls and admitted estimated total **≤$0.49 for the whole selected PR set**. This is not a verdict or semantic validation. Add an input fingerprint to `selection.json`: hashes of the complete saved `plan/evidence.json`, workflow and rubric provenance, plus bot pin and model. Include base/merge-base revisions and context content, not only PR heads; retargeting or changed base/source inputs invalidate report reuse.

State the model, PR heads, planned call count, estimate and warning before dispatch: **`$0.49` (or the approved budget) is an estimated admission budget, not a provider-enforced billing cap. Actual charges can exceed it.** Bundled Decisions API models (`google/gemini-decision-1`, `typesafe/jev-1.14`) are priced directly from OpenRouter's Decisions catalog (`$0` output tokens); if `plan/cost-plan.json` marks any call `assumed: true` (for example a custom chat router), also warn that planning fell back to assumed `$10/M` input + `$30/M` output pricing. If the user requires a hard ceiling, stop. Catalog/auth/head/context/admission failures stop before live dispatch.

Do not silently split the set into several $0.49 runs, shrink essential evidence or substitute a model. If one complete set cannot fit, ask the user to narrow scope or explicitly authorize a different review plan. Keep all attempts and their costs; do not reset counters to evade the budget.

## 3a. ADR-standard mode (review against a policy repository)

Use when the user names a policy repository as the standard, such as `GetDutchie/loyalty-marketing-policies`. One explanation, then one Decisions API call that rates the PR set against **every** ADR in the standard in parallel.

- Check out the policy repository (the branch the user names, else `main`) and pass `--standard <checkout>/standards/adrs.json`; the bot does not fetch it. If the user wants an unmerged ADR judged, use that branch and say so. Regenerate with `python3 standards/build_standard.py` when ADRs changed and confirm the JSON lists the expected ADR IDs.
- Use `--workflow <source>/workflows/adr-standard.json`, `--budget-usd 0.49` (typical Decisions API runs estimate ~$0.03–$0.06 and spend ~$0.03–$0.06 upstream; `--budget-usd 1.00` is available if explicitly approved by the user for a larger PR set) and `--max-calls 2`. `--standard` is rejected with other workflows and with `eval`.
- If a larger PR set exceeds `$0.49`, authorize the higher budget (up to `$1.00`) with the user before dispatch and replace `$0.49` in the unpaid-plan checks with the budget the user approved.
- The judge sees the complete diff, PR description and any `--context-path` files. The explanation packet has a hard 120,000-byte cap per run. A large PR set is refused before spending ("split the PR set or choose smaller explicit context"). Do not split or trim it yourself: report which PR exceeds the cap and ask the user to choose.
- Read `review/adr-ratings.json` for one status per ADR (`pass`, `fail`, `insufficient`, `not_applicable`) with scores 0 to 10 (and `null` for `not_applicable` / `insufficient`). Any failing blocking ADR makes the outcome `fail` (exit 1). The PR description is an author claim, not proof of behavior.

## 4. One live execution, with duplicate protection

Only after a run request, unambiguous selection, successful unpaid admission and a nonblank `OPENROUTER_API_KEY` in instance secrets (check without printing it). If missing, ask the user to configure the instance secret before taking a paid-run lock:

- Check the harness's existing background jobs and this skill's saved run records. If the same PR heads/model/workflow/context set is already running, follow its receipt; do not start another. For an accepted completed report with the same full input fingerprint from the fresh unpaid plan, show it unless the user explicitly requests a fresh rerun. Never reuse a completed grade based on head SHA alone.
- Atomically acquire a private instance-local `mkdir` lock at `$HOME/.local/state/final-review-bot/active.lock` before paid dispatch. Record the run path, selection and native job receipt there (0600). A failed acquisition means inspect/follow the existing operation, not delete a supposedly stale lock or launch another worker. Never start a second process merely because a watcher timed out.
- Run the **same verified arguments**, without `--dry-run`, into `$RUN_PARENT/review`. Do not overwrite/reuse the plan directory. The CLI independently rechecks heads and cost admission.
- Use one bounded native background job for `timeout --kill-after=10s 590s "$FRB" "${ARGS[@]}" --timeout-seconds 280 --out-dir "$RUN_PARENT/review"` (the job tool caps a job at 600s); retain its receipt and let completion wake the session. Do not add a persistent proc/daemon. A timeout/cancel may be billed.
- Save progress via `review/events.jsonl`, which is synced during work. Use bounded job tails or `tail -n 30` to inspect; don't dump prompts or raw provider errors into chat. Report the run directory/receipt early.
- **No automatic paid retry, continuation, fallback judge/model or rerun after a transport/validation failure.** A request-start event with no receipt is potentially billed. Preserve an uncertain-operation lock/record until the process outcome and user's next decision are known. Clear an owned lock only after verified process completion and inspection of report/receipts; never infer completion from a dead watcher alone.

For a source/GitHub failure, follow the instance's managed credential-rotation guidance. Do not look for old tokens or reauthenticate manually. A source retry does not authorize repeating a possibly billed review.

## 5. Read the proof and report honestly

Read `review/report.json`, `review/evidence.md`, `review/explain.md` and the final journal/receipt state. Check actual accepted outcomes, not exit code zero alone:

| State | Report |
|---|---|
| `pass` | Accepted judge result; summarize score, criterion findings and pinned evidence. Not browser execution or merge approval. |
| `fail` / exit 1 | Completed negative review; report actionable missing/violated criteria. Not a tooling success grade. |
| `not_applicable` | Explicitly not applicable, **not a compliant positive**. |
| `planned` | Unpaid plan only; no grade. |
| `insufficient` / exit 3 | Missing proof; do not infer compliance or repository-wide absence. |
| operational error / exit 2, timeout, cancelled or incomplete | No accepted final result; report attempt/billing uncertainty. Never green. |

In ADR-standard mode, report `adr-ratings.json` instead: summary counts, each applicable ADR's status, score and reason, and the ADRs judged not applicable (a not-applicable ADR means that rule was not reviewed for this PR). In the default workflow, cover ADR 0002's explicit flag-ON browser evidence, shared/ambient-page pristine/dirty/Save/navigation behavior, legacy flag-OFF coverage and evidence integrity. Explain each changed test's setup, mocked boundaries and actual assertions; static test-title presence alone does not prove this was done well or that a test ran.

In Decisions API mode, the judge returns calibrated probabilities and expected 0–10 scores (no prose quotes) and the CLI fails closed on refusals, missing keys, or score/verdict contradictions; in optional chat-judge mode, the evidence report also verifies exact substring quotes against pinned source. Neither mode proves semantic entailment or executed E2E tests. Separate observed source, model judgment and missing execution evidence.

Return selected PRs/heads, requested/returned models, accepted outcome/score, concise criterion findings with pinned citations (or calibrated probabilities in Decisions mode), reported actual cost vs estimate (report both OpenRouter `cost_usd` and BYOK `upstream_cost_usd` from receipts when present so `$0.00` BYOK OpenRouter billing is not reported as free), unpriced attempts, and private paths to `events.jsonl` and `evidence.md`. Preserve raw requests/responses/receipts privately. Never publish private PR source, ADR text, runtime reports or case identifiers to GitHub, Pages or a gist. Do not modify PRs, flags, review threads, source branches, deployments or merge gates.
