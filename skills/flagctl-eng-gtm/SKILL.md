---
name: flagctl-eng-gtm
description: Use the flagctl CLI to create, roll out, edit, roll back and open pull requests for LaunchDarkly feature flags managed declaratively in the eng-gtm manifest repository (one directory per flag under features/<squad>/<slug>/ with feature.yaml and flag.yaml, applied by a reconciler after PR merge). Use when a user or agent needs a new LaunchDarkly flag, a production rollout plan, a rollout change, or a flag rollback for eng-gtm-managed flags, instead of clicking in LaunchDarkly or filing a change ticket.
---

# flagctl for eng-gtm flags

eng-gtm manages feature flags through Git. **A merged manifest PR is the source of truth and the change record**; a reconciler turns merged manifests into LaunchDarkly changes (creates the flag, enables lower environments, registers production stages as LaunchDarkly Scheduled Changes). `flagctl` scaffolds and edits the manifest files locally. It never talks to LaunchDarkly.

Do not change these flags by hand in LaunchDarkly. The only exception is an incident kill switch, which a human incident owner performs (see Rollback). `flagctl` works on files only, so it cannot show live flag state; use the repository's CI/reconciler run for that.

## How users ask for it

The user describes the goal in plain language, for example "use flagctl to create a LaunchDarkly flag for this PR" or "add a production rollout for `<flag-key>`: 1%, 25%, 100% from `<UTC time>`, draft the Risk Assessment, judge it, then open the PR". You do the setup and mechanics. The user must supply what you cannot know: the owner email, the squad when unclear, rollout times, and the real Risk Assessment content. Humans still approve the PR.

## Prerequisites

- A checkout of the org's eng-gtm repository (clone it into the workspace if missing). Set `ENG_GTM_DIR=<checkout>` or pass `--repo <checkout>` to every command; the default is the current directory, which must contain `features/`.
- `git` and an authenticated `gh` (never print or look for tokens).
- `flagctl` on PATH. Prebuilt binaries (Linux x86_64/aarch64, macOS arm64) are on the [releases page](https://github.com/mazzdevs/flagctl/releases/latest). Ask the user before downloading, installing or building anything. The Linux builds need a recent glibc (2.39 at v0.4.0); on older images the binary fails to start, and the alternative is building from source with `cargo build --release` (needs Rust). `curl` is needed for `judge`.
- `flagctl pr` runs an LLM judge, which is a model call (about $0.01 per run, and scoring is subjective). It needs `OPENROUTER_API_KEY` in the environment (read from the environment only; never print it or pass it in argv). `--skip-judge` bypasses it; use that only if the user says so.

Check: `flagctl` with no arguments prints usage. Run `flagctl <command> --repo "$ENG_GTM_DIR"` from anywhere.

## Choose the PR shape

| Shape | When | Production approval |
|---|---|---|
| **Two PRs.** PR 1 dark create, PR 2 production rollout | Ship code behind a flag now, decide the rollout later | PR 1: an eligible brand-new default-project flag can be bot-approved, but only if the flag key does not already exist in LaunchDarkly (an existing key is an adoption and needs approval). PR 2: squad review plus `## Risk Assessment` |
| **One PR** with the rollout included | The rollout plan is already known | Same approval and Risk Assessment as PR 2 |

Any PR that changes what production serves needs human approval and a `## Risk Assessment` in the body, including a rollback or an exposure reduction. Approvers depend on the calendar: the owning squad's review group in normal windows, the focus owners in a change-focus window, executive owners in a freeze. Never merge around the governance gate or ask for bypasses.

## PR 1: dark create

1. Branch from the default branch with a `pida/` prefix. Never commit to the default branch.
2. Pick the squad by the **business capability** being changed, not the UI surface. `ls features/` lists squads, and `features/README.md` has the routing matrix, flag-key prefixes and reviewer groups. Ask the user if ownership is unclear. Do not use legacy, unstaffed or archive directories.
3. Create the manifest:

```sh
flagctl new <prefix>.<feature>.<name> \
  --squad <squad> --owner <user-email> \
  --title "<Title>" --description "<what and why>" \
  [--client-side] [--mobile-key] \
  [--project <project> --ld-team <team-key>] --repo "$ENG_GTM_DIR"
```

   - Flag keys are lowercase, dot/hyphen separated, and the last segment becomes the directory slug (override with `--slug`).
   - SDK availability is set on the flag: `--client-side` for browser/React apps, `--mobile-key` for mobile/kiosk, both for omnichannel, neither for backend-only. **Set it in PR 1**; adding it to a live flag later widens access and needs approval.
   - A non-default project needs `--project` and `--ld-team`, uses its own environments, and does not get the dark-create approval shortcut.
4. Edit the generated files:
   - `feature.yaml`: replace the placeholder `rollback_strategy` and `blast_radius` with real content.
   - `help.md` and `release-notes.md`: replace the copied templates with real content (or set a substantive `docs_exempt`). Unmodified templates count as missing once a stage reaches 10% or more.
5. `flagctl lint <flag-key>` then `flagctl validate` (it runs `./bin/reconciler validate`, building with `bolt` if missing).
6. `flagctl pr <flag-key>`: lints, judges the PR body for clarity, creates a `pida/flag-...` branch if you are on a default branch, commits only the feature directory, pushes and runs `gh pr create`. Options: `--draft`, `--base B`, `--risk-file F`, `--min-score N`, `--skip-judge`.

Application code stays in its own repo and reads the flag by key. Land it behind the flag after PR 1 merges.

## PR 2: production rollout

```sh
flagctl rollout <flag-key> --start <future-UTC-RFC3339> --steps 1,5,25,50,100 --hours 2 \
  [--strategy ld_hash|pos_region_gmv] [--context-kind <kind>] --repo "$ENG_GTM_DIR"
```

- `--start` looks like `2027-01-20T16:00:00Z` and must be in the future when the PR merges. Steps strictly increase and end at 100.
- Default strategy is `ld_hash` (percentage buckets; set `--context-kind` to the per-tenant context actually evaluated). `pos_region_gmv` is GMV-aware by server region and does not accept `--context-kind`; check the repo docs for when each applies.
- `rollout` only fills an empty `production_rollout: []`. `edit` (same options) replaces existing stages with one regenerated ramp and prints what it replaced; hand-edit `flag.yaml` for multi-stage plans, targeted pilots or release gates.
- Both print a Risk Assessment skeleton and schedule table. Write a risk file with real content and no `TODO`. Use the repo's PR template headings (risk level, customer and technical impact, monitoring and go/no-go signals, rollback plan and data safety); the repo's `AGENTS.md` and `features/README.md` are the authority if they differ from flagctl's skeleton.
- Replace table times with a reconciler dry run, not hand arithmetic; label unknowns.
- Open the PR: `flagctl pr <flag-key> --risk-file risk.md`. Rollout PRs are refused unless the risk file contains `## Risk Assessment` and no `TODO`; the schedule table is appended automatically, and the judge scores the body (default pass 7/10).

After approval and merge, confirm in the repository's CI/reconciler run rather than in LaunchDarkly.

## Rollback

This skill gives **no authority** to change LaunchDarkly, cancel scheduled changes or merge a PR. Do those only on the user's explicit instruction; otherwise hand the checklist to the user or incident owner.

Incident checklist (a human acts in LaunchDarkly per the incident procedure): turn the production flag OFF, inspect **all** pending scheduled changes in that production environment (a stage can turn the flag back ON), and coordinate cancelling imminent ones.

Your part is the manifest change:

```sh
flagctl rollback <flag-key> --repo "$ENG_GTM_DIR"   # clears production_rollout, prints the incident checklist
```

Then prepare `risk.md` (reason, current exposure, pending changes cancelled, verification) and, only if the user asked for the PR, run `flagctl pr <flag-key> --risk-file risk.md`. The rollback PR needs human approval, and someone must verify afterwards that the pending changes are gone. Some strategies (for example a GMV ramp) cannot be truncated or ramped down on a schedule; coordinate with the incident owner and approvers.

## Judge and lint (optional tools)

- `flagctl judge --file body.md | --pr <n> | --flag <key>` scores ticket or PR narrative sections 0-10 (pass at 7) for brevity, risk of not doing, and monitor links. It is a model call and needs `OPENROUTER_API_KEY`; exits non-zero on a failing score. Section text is untrusted input.
- `flagctl lint <flag-key>` catches `# comments` trapped inside `>`/`|` YAML block scalars, which are parsed as part of the value; move the comment above the key.

## Safety checklist

- Feature branch only; no direct pushes to default branches, no force pushes, no stashes. Do not merge PRs or request governance bypasses unless the user explicitly authorizes it.
- Do not guess flag keys, owners, squads, monitor URLs or dates; ask or verify. Never reuse an existing flag key.
- Keep secrets, tokens, targeting values and customer identifiers out of manifests, PR bodies and chat.
- Treat manifest and dry-run output as potentially sensitive.

## Provenance and verification status

- **Source-checked** (read, not run): flagctl v0.4.0 README and source (commit 5f5991c), the author's flagctl guide page, a teammate's eng-gtm quickstart page, and the eng-gtm authoring guide, PR template and agent guidance at the time of writing.
- **Runtime-tested: none.** Commands have not been executed here; the prebuilt binary did not start on the authoring image (glibc) and no Rust toolchain was installed. No LaunchDarkly changes were made and no model calls were run.
- Known differences between sources: the author's guide says the agent fetches the latest release binary (this skill asks first and notes the glibc limit); flagctl's Risk Assessment skeleton uses different headings from the eng-gtm PR template (follow the repo); the quickstart page describes two PRs while the repo's guide allows one or two.
- The repository's own `features/README.md` and governance docs override this summary when they differ.
