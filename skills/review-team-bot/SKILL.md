---
name: review-team-bot
description: Run review-team-bot on a PR or related set of PRs locally in this Flux instance using a single-JSON team manifest (review-team.json) and parallel OS Rust worker processes (default: correctness + conciseness with ADRs 0003–0005 for over-guarding). Use when the user says "flux, run the review-team-bot", "run review-team-bot", or asks for a multi-agent PR review. Clones the pinned GitHub repository and builds its Rust CLI with Cargo when this instance has no verified installation. Saves a deterministically merged team report, manifest provenance, per-agent findings, ADR assessments, and OpenRouter/BYOK receipts.
---

# Multi-agent PR review with `review-team-bot`

Run one source-grounded, multi-agent review of a **verified PR or related PR set** locally in this Flux instance. `review-team-bot` loads a **single JSON team manifest** (`review-team.json`, `schema_version: 1`), snapshots the PR(s) once, and launches **one independent OS Rust child worker process per agent in parallel**, then deterministically merges all findings, manifest provenance, and receipts into private `0700`/`0600` artifacts. This is a static source review, **not test execution or merge approval**.

An explicit **run** request authorizes one live invocation under the cost policy below, after unpaid dry-run admission. Authoring/installing this skill, asking about it, or requesting a dry run does **not** authorize paid generation.

- **Public source:** https://github.com/mazzdevs/review-team-bot
- **Visual Plain-English Guide (VAPE Page):** https://vape-pages.dutchie.dev/review-team-bot-guide/

## 1. Establish PR scope and team manifest

1. Identify the target PR or related PR set from the user's request or active task metadata. Call Flux's `list_workspace_repos` tool (Pida: `vape_list_workspace_repos`) when reviewing active workspace work, and verify every candidate fresh through `gh`:

```bash
gh pr view <NUMBER> -R <OWNER/REPO> \
  --json url,state,isDraft,headRefOid,headRefName,baseRefName,changedFiles,additions,deletions
```

Confirm each PR's state, draft status, and immutable 40-character head SHA. Uncommitted/unpushed local edits are **excluded by default**; overlay them only when the user asks, via `--local-dir [OWNER/REPO=]PATH` (never push local changes as part of this skill).

2. Show the selected scope briefly (`repo#number · head · draft status · files/lines`). If scope is ambiguous, ask **one selection question** before proceeding.
3. Select the team manifest and agents:
   - **Default manifest** (bundled at `<source>/review-team.json`, `default-review-team`, `schema_version: 1`):
     - `correctness` (`z-ai/glm-5.4`, `api: chat`) — logic bugs, unsafe casts, stale-state hazards, error handling, behavioral regressions.
     - `conciseness` (`anthropic/claude-sonnet-5.5`, `api: chat`) — enforces pinned ADRs `0003`, `0004`, and `0005` from `mazzdevs/mazzdevs-swe-preferences`, targeting **over-guarding** (redundant invariants already guaranteed upstream), defensive-test bloat, query-cache patching, and effect-based form syncing.
   - Custom manifests can be passed via `--manifest ./path/to/review-team.json` or an immutable pinned remote manifest `--manifest github:<owner>/<repo>@<40-char-sha>:<path>` (remote manifests disallow local `kind: "file"` sources for security).
   - Prefer fast, high-value OpenRouter models (`google/gemini-3.8-flash`, `z-ai/glm-5.4`, `anthropic/claude-sonnet-5.5`) when overriding models. Pass repeated `--agent <id>` to select specific agents (including `enabled: false` opt-in agents), or `--model` / `--model-for <agent>=<provider/model>` when requested. Never silently drop a blocking agent.

## 2. Pinned CLI — clone and build locally with Rust

**Do not assume `review-team-bot` is pre-installed in this Flux instance.** Installing this Library skill installs instructions, not the executable. On first use, clone `mazzdevs/review-team-bot`, check out the pinned commit, and build locally with Cargo into this instance's private cache (no global `cargo install` or PATH edits).

**Pinned implementation: `f9cc199cad4c51ba5a299bf958302f1d079791aa`** (`main`, PR #3: single-JSON manifest standard `schema_version: 1`, `spec/manifest-v1.md`, `schema/review-team.schema.json`, `review-team.json`, local & pinned `github:` manifests, parallel Rust worker sub-agents, default `correctness` on `z-ai/glm-5.4` + `conciseness` on `anthropic/claude-sonnet-5.5` with ADRs `0003`–`0005`, Chat JSON + Decisions API support, deterministic report merge with manifest provenance, `$4.00` budget ceiling, BYOK `upstream_cost_usd` receipts; CI run `49622821612` passed). Do not follow `latest` or switch pins silently.

Requires existing Rust 1.89+, `gh`, `git`, `curl`, GNU `timeout`, and `sha256sum`. If Rust/Cargo is only inside a Bolt toolchain or `~/.cargo/env`, prepend it to `PATH` in the same shell. If Rust/Cargo is not installed at all, ask permission before installing user-level rustup (`~/.cargo`, no sudo).

Execute this **standalone Bash block** at the start of any shell that plans or runs a review (a valid cache verifies its SHA-256 without rebuilding; an unexpected, dirty, or hash-mismatched cache stops cleanly):

```bash
set -euo pipefail
umask 077
BOT_COMMIT=f9cc199cad4c51ba5a299bf958302f1d079791aa
CACHE="$HOME/.cache/review-team-bot/$BOT_COMMIT"
SOURCE="$CACHE/source"
RTB="$CACHE/build/release/review-team-bot"
MANIFEST="$SOURCE/review-team.json"
for tool in gh git cargo rustc curl timeout sha256sum; do command -v "$tool" >/dev/null; done
for path in "$HOME/.cache" "$HOME/.cache/review-team-bot" "$CACHE" "$SOURCE" "$CACHE/build" "$CACHE/build/release"; do test ! -L "$path"; done
mkdir -p "$CACHE"
chmod 700 "$HOME/.cache/review-team-bot" "$CACHE"
SETUP_LOCK="$CACHE/setup.lock"
mkdir "$SETUP_LOCK"
trap 'rmdir "$SETUP_LOCK"' EXIT
test ! -L "$SOURCE"
if test ! -e "$SOURCE"; then
  gh repo clone mazzdevs/review-team-bot "$SOURCE" -- --no-checkout --quiet >&2
  git -C "$SOURCE" fetch --no-tags origin "$BOT_COMMIT" >&2
  git -C "$SOURCE" checkout --detach "$BOT_COMMIT" >&2
fi
ORIGIN=$(git -C "$SOURCE" remote get-url origin)
case "$ORIGIN" in
  https://github.com/mazzdevs/review-team-bot|https://github.com/mazzdevs/review-team-bot.git) ;;
  *) printf '%s\n' 'Unexpected source remote; stopping.' >&2; exit 1 ;;
esac
test "$(git -C "$SOURCE" rev-parse --verify HEAD)" = "$BOT_COMMIT"
test -z "$(git -C "$SOURCE" status --porcelain --untracked-files=all)"
test ! -L "$RTB" && test ! -L "$CACHE/binary.sha256"
if test -e "$RTB" || test -e "$CACHE/binary.sha256"; then
  test -x "$RTB" && test -f "$CACHE/binary.sha256"
  EXPECTED=$(<"$CACHE/binary.sha256")
  [[ "$EXPECTED" =~ ^[0-9a-f]{64}$ ]]
  ACTUAL=$(sha256sum "$RTB")
  test "${ACTUAL%% *}" = "$EXPECTED"
else
  test ! -e "$CACHE/build"
  env -i HOME="$HOME" PATH="$PATH" \
    RUSTC="${RUSTC:-$(command -v rustc)}" \
    RUSTUP_HOME="${RUSTUP_HOME:-$HOME/.rustup}" \
    CARGO_HOME="${CARGO_HOME:-$HOME/.cargo}" \
    CARGO_TARGET_DIR="$CACHE/build" \
    cargo build --release --locked --manifest-path "$SOURCE/Cargo.toml" >&2
  test -x "$RTB" && test ! -L "$RTB"
  ACTUAL=$(sha256sum "$RTB")
  printf '%s\n' "${ACTUAL%% *}" > "$CACHE/binary.sha256"
fi
printf 'Verified CLI: %s\n' "$RTB"
"$RTB" manifest validate --manifest "$MANIFEST"
rmdir "$SETUP_LOCK"
trap - EXIT
```

## 3. Unpaid dry-run admission first

Create a private run parent beneath `$HOME/.local/state/review-team-bot/runs/` (`0700` dirs, `0600` files) and let the CLI create fresh `dry-run` and `review` subdirectories.

Build an argument array (one `--pr` per PR in the set; add `--agent`, `--context`, or `--local-dir` only when needed):

```bash
RUN_PARENT=$(mktemp -d "$HOME/.local/state/review-team-bot/runs/run-XXXXXX")
chmod 700 "$RUN_PARENT"
ARGS=(review
  --pr 'owner/repo-a#123'
  --pr 'owner/repo-b#456'
  --manifest "$MANIFEST"
  --budget-usd 4.00
  --timeout-seconds 180)
```

Run the unpaid dry-run with `OPENROUTER_API_KEY` removed so **zero paid requests** can leave the pod:

```bash
env -u OPENROUTER_API_KEY timeout --kill-after=10s 180s \
  "${RTB:?verify CLI in this shell}" "${ARGS[@]}" \
  --dry-run --output "$RUN_PARENT/dry-run"
```

Inspect `$RUN_PARENT/dry-run/team-report.json`:
- Verify manifest provenance (`manifest.name`, `manifest.source_ref`, `manifest.sha256`), confirm every selected agent spawned a dry-run worker (`status: "dry_run"`, `verdict: "DRY_RUN"`), resolved its expected model and pinned ADRs/skills, and fits within `--budget-usd`.
- Default and ceiling budget is **`$4.00`** (use manifest `budget_usd` or `--budget-usd` to set a tighter limit when desired). If a multi-PR set exceeds `$4.00` or the 180 KB compact prompt bound, stop and ask the user to narrow scope rather than silently dropping PRs or agents.
- Always note before live dispatch: **the budget is a pre-flight estimated admission limit, not a provider-enforced billing cap.**

## 4. One live multi-agent execution

Only after an explicit run request, passing dry-run admission, and confirming `OPENROUTER_API_KEY` is nonblank in the environment (check `[ -n "${OPENROUTER_API_KEY:-}" ]` without ever printing it):

```bash
timeout --kill-after=10s 540s \
  "${RTB:?verify CLI in this shell}" "${ARGS[@]}" \
  --output "$RUN_PARENT/review"
```

- `review-team-bot` acquires its own `O_EXCL` lock at `$HOME/.local/state/review-team-bot/active.lock` and spawns one parallel OS Rust child worker per agent (`workers/<agent>/bundle.json`, `request.json`, `receipt.json`, `result.json`).
- **Exit codes:** `0` = `PASS` (or `DRY_RUN`), `1` = CLI/manifest/budget/auth error before workers finished, `2` = blocking agent `FAIL` or worker `ERROR`.
- **No automatic paid retries or fallback models.** If any worker fails or times out, report the error and any saved receipt/billing uncertainty honestly; never rerun automatically.

## 5. Report proof and findings

Read `$RUN_PARENT/review/team-report.json` and `$RUN_PARENT/review/team-report.md` and present a concise, verified summary:

| Team Verdict | Meaning |
|---|---|
| `PASS` (exit 0) | All workers completed and all blocking agents passed. Not test execution or merge approval. |
| `FAIL` (exit 2) | All workers completed; one or more blocking agents reported failing score/findings/ADR violations. |
| `ERROR` (exit 2) | One or more worker processes failed, refused, or timed out. **Never report as PASS.** |
| `DRY_RUN` (exit 0) | Unpaid pre-flight check only; no model review was performed. |

Always include:
1. Reviewed PR(s) and pinned head SHAs, plus manifest provenance (`manifest.name`, `source_ref`, `sha256` prefix).
2. Per-agent table: agent, model, worker PID, status, verdict, score, finding count, and duration.
3. Merged findings ordered by severity with `[agent]` tag, `file:line`, ADR ID (e.g., `ADR 0003`/`0004`/`0005`), verbatim evidence, and concrete suggestion (highlighting over-guarding findings from `conciseness`).
4. Cost totals reporting **both** OpenRouter `reported_cost_usd` and BYOK `upstream_cost_usd` (so `$0.00` BYOK OpenRouter billing is never presented as free) vs. pre-flight estimate.
5. Private artifact paths (`$RUN_PARENT/review/team-report.md` and `team-report.json`). Never publish private PR diffs, ticket IDs, or run artifacts to public GitHub repos or gists. Never modify PRs, branches, flags, or merge gates.
