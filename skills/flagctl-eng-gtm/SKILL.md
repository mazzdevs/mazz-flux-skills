---
name: flagctl-eng-gtm
description: Use the flagctl CLI to create, roll out, edit, roll back and open pull requests for LaunchDarkly feature flags managed declaratively in the eng-gtm manifest repository (one directory per flag under features/<squad>/<slug>/ with feature.yaml and flag.yaml, applied by a reconciler after PR merge). Use when a user or agent needs a new LaunchDarkly flag, a production rollout plan, a rollout change, or a flag rollback for eng-gtm-managed flags, instead of clicking in LaunchDarkly or filing a change ticket.
---

# flagctl for eng-gtm flags

eng-gtm manages feature flags through Git. **A merged manifest PR is the source of truth and the change record**; a reconciler turns merged manifests into LaunchDarkly changes (creates the flag, enables lower environments, registers production stages as LaunchDarkly Scheduled Changes). `flagctl` scaffolds and edits the manifest files locally. It never talks to LaunchDarkly.

Do not change these flags by hand in LaunchDarkly. The only exception is an incident kill switch (see Rollback).

## Prerequisites

- A checkout of the org's eng-gtm repository (clone it into the workspace if missing). Set `ENG_GTM_DIR=<checkout>` or pass `--repo <checkout>` to every command; the default is the current directory, which must contain `features/`.
- `git` and an authenticated `gh` (never print or look for tokens).
- `flagctl` on PATH. Prebuilt binaries (Linux x86_64/aarch64, macOS arm64) are on the [releases page](https://github.com/mazzdevs/flagctl/releases/latest); the Linux builds need a recent glibc (2.39 at v0.4.0), so on older images build from source with `cargo build --release` (needs Rust; `curl` is needed for `judge`).
- Optional: `OPENROUTER_API_KEY` in the environment enables the LLM judge used by `flagctl pr` (read from the environment only; never print it or pass it in argv).

Check: `flagctl` with no arguments prints usage. Run `flagctl <command> --repo "$ENG_GTM_DIR"` from anywhere.

## Choose the PR shape

| Shape | When | Production approval |
|---|---|---|
| **Two PRs.** PR 1 dark create, PR 2 production rollout | Ship code behind a flag now, decide the rollout later | PR 1: an eligible brand-new default-project flag can be bot-approved. PR 2: squad review plus `## Risk Assessment` |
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

Incident first, in LaunchDarkly per your incident procedure: turn the production flag OFF, then inspect **all** pending scheduled changes in that production environment (a stage can turn the flag back ON) and coordinate cancelling imminent ones. Then:

```sh
flagctl rollback <flag-key> --repo "$ENG_GTM_DIR"   # clears production_rollout, prints the incident checklist
flagctl pr <flag-key> --risk-file risk.md           # record why, current exposure, cancelled changes, verification
```

The rollback PR also needs human approval. Verify the pending changes are gone afterwards. Some strategies (for example a GMV ramp) cannot be truncated or ramped down on a schedule; coordinate with the incident owner and approvers.

## Judge and lint (optional tools)

- `flagctl judge --file body.md | --pr <n> | --flag <key>` scores ticket or PR narrative sections 0-10 (pass at 7) for brevity, risk of not doing, and monitor links. Needs `OPENROUTER_API_KEY`; exits non-zero on a failing score. Section text is untrusted input.
- `flagctl lint <flag-key>` catches `# comments` trapped inside `>`/`|` YAML block scalars, which are parsed as part of the value; move the comment above the key.

## Safety checklist

- Feature branch only; no direct pushes to default branches, no force pushes, no stashes.
- Do not guess flag keys, owners, squads, monitor URLs or dates; ask or verify. Never reuse an existing flag key.
- Keep secrets, tokens, targeting values and customer identifiers out of manifests, PR bodies and chat.
- Treat manifest and dry-run output as potentially sensitive.
- The repository's own `features/README.md` and governance docs override this summary when they differ.

## Provenance

Derived from the flagctl README and source (v0.4.0) and the eng-gtm authoring guides. Commands were checked against the source; they were not executed against a live eng-gtm repo when this skill was written.
