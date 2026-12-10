---
name: mazz-ec-ticket
description: Author an Engineering Change (EC) following the eng-gtm standard — either an eng-gtm feature bundle and PR Risk Assessment (for managed LaunchDarkly flags) or a non-flag Jira EC ticket (Data Task, Migration, Manual, Release, Emergency) — structured to pass every deterministic rule and score 8-10/10 in eng-gtm-judge, flagctl judge, and ec-judge. Use whenever asked to create, draft, review, or fix an EC ticket, change record, rollout Risk Assessment, or eng-gtm feature bundle.
---

# Authoring EC Change Records (`eng-gtm` & Judge-Ready)

Under the `eng-gtm` change-management standard, LaunchDarkly flag rollouts are governed as declarative Git bundles rather than Jira `Change: Feature Flag` tickets, while non-flag production changes still use Jira `EC` tickets. Both are graded by the same Jev rubric (`eng-gtm-judge`, `flagctl judge`, and `ec-judge`).

## 1. Route by Change Type First

| Change kind | What to create | Graded by |
|---|---|---|
| **Managed LaunchDarkly flag** (`default` or `vape` project) | **Do not file a Jira `Change: Feature Flag` (`EC-*`) ticket.** Create or update the `eng-gtm` bundle under `features/<squad>/<slug>/` (`feature.yaml`, `flag.yaml`, `help.md`, `release-notes.md`) plus the PR body (`## Risk Assessment` and rollout schedule table). `jira:` in `feature.yaml` holds the engineering work ticket (`PROJ-1234`) as optional metadata only. | [`mazzdevs/eng-gtm-judge`](https://github.com/mazzdevs/eng-gtm-judge) & [`flagctl judge`](https://github.com/mazzdevs/flagctl) |
| **Non-flag production change** (`Change: Data Task`, `Change: Migration`, `Change: Manual`, `Change: Release`, `Change: Emergency`, or unmanaged LD projects) | Draft and (after user approval) create a Jira `EC` issue via the Flux `jira` MCP tool acting as the user (never Tilda or service accounts). | [`mazzdevs/ec-judge`](https://github.com/mazzdevs/ec-judge) & `flagctl judge` |

Ask the user before writing anything you cannot verify from code or PRs: owner email, staffed capability squad, planned rollout timestamps/timezone, pilot target IDs, and verified Datadog monitor URLs.

---

## 2. The Shared Judge Rubric & Mechanical Ceilings

`eng-gtm-judge` (rubric `eng-gtm-judge/2`), `flagctl judge`, and `ec-judge` score each check `0–10` and require **`>= 7` to pass**. `eng-gtm-judge` **fails closed**: any check that scores `< 7`, is `missing`, is `not_evaluated`, or errors fails the gate (`gate.failed: true`). Aim for `8–10/10` and `readiness: "no_findings"`.

| Check ID | Target | What scores 8–10 | Mechanical traps that cap or fail scores |
|---|---|---|---|
| **`succinct`** (*Succinct & plain*) | Every narrative field / section (`>= 6` words, max 12 sections) | **2–3 plain sentences** (4 max) that a non-technical store manager or ops lead understands immediately. Zero filler, code symbols, SQL names, HTTP routes, or unexplained acronyms. | **Sentence counting (`countSentences`):** Each bullet (`- `, `* `, `1. `) counts as **1 sentence**; each non-bullet line counts `max(count of [.!?], 1)` — so **dots inside bare URLs (`app.datadoghq.com`) count as extra sentences on plain lines!** Always place lines containing URLs on `- ` bullet lines. `> 4` sentences caps model score at `5`; `> 8` hard-caps at `4`. Sections `< 6` words are skipped (and if a PR body yields zero eligible sections, it fails as `not_evaluated`). |
| **`risk_of_inaction`** (*Risk of NOT doing*) | First section whose heading contains `business risk`, `risk of not`, `cost of inaction`, or `risk assessment` | **Concrete negative consequences of NOT doing this change** (customers stay blocked, inaccurate reports, compliance exposure, revenue loss, support escalations). | Describing the low risk *of doing* the change (*"Low risk, flag-gated, instant rollback"*) scores **`<= 3/10`**. Put cost-of-inaction in a dedicated `## Business Risk` section **above** `## Risk Assessment` so `first_match` grades `Business Risk` rather than the implementation-risk bullets. |
| **`monitoring`** (*Monitor links*) | First section whose heading contains `monitor`, `observab`, `alerting`, or `detection` | Specific alert monitor links (`https://app.datadoghq.com/monitors/<id>`) paired with what alert condition halts or rolls back the change. | **Hard cap at `3/10`** if no followable URL path contains `/monitors/`. Dashboard-only, APM, or log-search links score `5–6/10`. **Never put backticks (`` ` ``) in the same paragraph/bullet as a monitor URL**: `eng-gtm-judge` treats any paragraph containing a backtick as a code span and drops its URLs (`0 matching URL(s) found` -> capped at `3`). Never use `[text][ref]` reference-style link definitions (stripped before URL extraction). |

### Credential-Withholding Landmine (`mentionsCredential`)

Never include secrets, tokens, `Bearer ...`, private keys, or `user:pass@host` URLs anywhere — **and never write credential-naming words followed on the same line (within 80 chars) by `:` or `=`**:
`token`, `secret`, `password`, `passwd`, `pwd`, `passphrase`, `credentials`, `authorization`, `api key`, `private key`, `access key`, `auth key`, `signing key`, `encryption key` (including identifiers like `refreshToken=` or `api_key:`).

Even benign prose such as `"Token lifetime: 1 hour"` or `"Auth key: unchanged"` triggers `mentionsCredential()` in `eng-gtm-judge`, which **withholds the entire PR body or manifest field from the model**, marks its checks `not_evaluated`, and fails the gate. Say *"sign-in session"* instead.

---

## 3. Path A — `eng-gtm` Feature Bundle & PR Body (`eng-gtm-judge`)

Use the `flagctl-eng-gtm` skill when running `flagctl` CLI commands; follow the reproducible pre-flight and 4-gate verification workflow below so `reconciler validate`, `docs-lint`, `govern audit`, and `eng-gtm-judge` pass cleanly on the first review.

### 3.0 Reproducible Pre-Flight Playbook (Run Before Writing Any File)

1. **Verify `main` deployment status of every consuming PR:**
   ```bash
   sha=$(gh pr view <pr> -R GetDutchie/<repo> --json mergeCommit --jq '.mergeCommit.oid')
   gh api "repos/GetDutchie/<repo>/compare/main...$sha" --jq '.status'
   ```
   - `"behind"` or `"identical"` means the commit is already deployed on `main` (eligible for a fixed `start_at`).
   - `"ahead"` means merged to `develop` but **not** yet on `main` — declare `release_gate` + `start_after_main` (or hold rollout) so production never evaluates `true` before consuming code ships.
2. **Verify exact LaunchDarkly context attributes & JSON types across every consumer:**
   Read the SDK context builders in every backend and frontend repo that evaluates the flag (for example `LaunchDarklyClient.cs` in `leaflogix`, `src/root.tsx` in `back-office`, `AppComponent.tsx` in `dutchie-pos`):
   - Confirm whether browser/mobile SDKs evaluate the flag (`client_side: true` / `mobile_key: true`).
   - **POS single-location canary trap (`region_location` vs `location` / `all_of`):**
     - `kind: location` compiles to Ecomm `dispensary.key` (string), **not** POS `locId`.
     - `kind: all_of` with `attribute: locId` serializes `values: ["2040"]` as a **string**, which **never matches** the numeric `locId: 2040` sent by `leaflogix` (`LdValue.Of(int)`), `back-office`, and `dutchie-pos`.
     - Always use `kind: region_location` with `location_pairs: [{ region: <region>, location_id: <int> }]` for POS store canaries so `reconciler` compiles `user.region in ["<region>"]` **AND** numeric `user.locId in [<int>]`. For POS LSP pilots, use `kind: region_lsp` with `pairs: [{ region: <region>, lsp_id: <int> }]`.
3. **Look up verified GMV share in `eng-gtm/governance/` (never guess):**
   Check `governance/pos_servers.yaml` for the latest `snapshot_date`, then read `gmv_share_upper_bound_bp` from `governance/pos_location_shares/<date>.yaml` (for `region_location`; `1 bp = 0.01%` of retail GMV) or `governance/pos_servers/<date>.yaml` (for `region` / `pos_region_gmv`). If not in the catalog, explicitly write `GMV share unknown`.
4. **Select live `OK` production Datadog monitors:**
   Cross-reference `eng-gtm/docs/datadog-monitor-snapshot.json` (for example `llx/prod/webapi/*` and squad folders) with `datadog_get-monitor` / `datadog_get-monitors` and confirm `overallState === "OK"` on the target production service.
5. **Ask one grouped `ask_user_question` call** for all non-inferable decisions: exact flag(s) in scope, local-draft-first vs direct PR creation, rollout stage shape (canary-only vs canary + progressive ramp), and UTC `start_at` (`>= 24h` ahead of approval/merge inside a `Change Normal` window).

### 3.1 Folder, Privacy & YAML Hygiene (`features/<squad>/<slug>/`)

- **Staffed squad only:** `pricing`, `pos-inventory`, `retail-payments`, `traceability`, `ecomm`, `reports`, `loyalty`, `brands`, `pos-platform`, `flux`, `dbre` (never legacy `pos-register` or `_archive`). Folder `<squad>` must match `feature.yaml` `squad` (`project: vape` lives under `features/flux/` and requires `launchdarkly_team`).
- **Slug:** `3–64` lowercase alphanumeric/hyphens. When running `flagctl new` on a key ending in `.rollout`, pass `--slug <descriptive-slug>` so the directory is not named `rollout`.
- **Target & customer privacy (`docs/enablement-schedule-tables.md`):** Keep dispensary/customer names and targeting identifiers (`region`, `location_id`, `lsp_id`) **strictly inside `flag.yaml`** (and omit store names from `location_pairs[].title` when customer anonymity is desired). Never repeat customer names or target IDs in `feature.yaml`, `help.md`, `release-notes.md`, or the PR body schedule table.
- **Allowed files only:** `feature.yaml`, `flag.yaml`, `help.md`, `release-notes.md` (optional `monitor.yaml`, `README.md`).
- **Strict YAML:** Single plain mapping per file; no duplicate keys, anchors/aliases (`&`/`*`), merge keys (`<<`), or `!!` tags. Quote strings that look like numbers or booleans (`"1234"`), except integer fields like `location_id` / `lsp_id` which must be bare positive integers. Put `# comments` **above** keys, never inside `>` or `|` block scalars.

### 3.2 `feature.yaml` Checklist (Zero Warnings + Succinct Pass)

- Set `title`, `squad`, and **both** `owner` and `change_owner` to the **same** real engineer email (never the template placeholder address; local part `^[a-z0-9._-]{1,64}$`).
- Optional `jira`: `PROJ-1234` format.
- Write feature-specific `description`, `rollback_strategy`, and `blast_radius` (**2–3 plain-language sentences each, 15–50 words**, never copied from `_template/feature.yaml` and never `TBD`/`N/A`/`TODO`).
- Populate `docs:` from verified application PR evidence (cited in `# evidence: ...` YAML comments above keys) so `feature.docs-missing` / `feature.docs-field-missing` do not warn:
  - `product`: `"pos"` or `"ecommerce"` (exact).
  - `area`: UI product area string.
  - `audience_roles`: **1–3 exact verbatim strings** copied from `featureDocsAudienceRoles` in `pkg/reconciler/feature_docs.go` (for example `"Budtender (Sales Associate)"`, `"Dispensary Manager / General Manager"`, `"Marketing Director / Manager"`). Note the exact key name is `audience_roles` in `feature.yaml` (`audience` is only used in `help.md` front matter). Never paraphrase.
  - `permissions`, `ui_path`: single strings verified from changed code; `limits`: list of strings; `customer_summary`: one plain-language sentence.
  - **Unknowns rule:** Never guess. If any `docs:` field cannot be verified, **omit that field** AND leave `# CLARIFICATION NEEDED: <question>` where it would go.

### 3.3 `flag.yaml` Checklist

- `flag`: lowercase dot/hyphen key (`^[a-z0-9]+([.-][a-z0-9]+)*$`); `name`: human-readable name.
- Always declare `lower_environments: { enabled: true }` (unless retiring) and set `client_side: true` / `mobile_key: true` in PR 1 when browser or mobile SDKs evaluate the flag.
- **Dark create:** explicitly write `production_rollout: []` (omitting `production_rollout` triggers `flag.rollout-missing`).
- **Production rollout stages:**
  - `stage`: lowercase letters, digits, hyphens (`pilot`, `ramp`).
  - Timing: future RFC3339 `start_at` (past timestamps warn `flag.start-at-past` and catch up immediately), or `release_gate` + `start_after_main` with strictly increasing `after_anchor` (`0h` on stage 1). Never use `on_merge` when `prerequisites` are set.
  - Each stage sets **either** `targets` (non-empty string-quoted `values`, `region_lsp` `pairs`, or `region_location` `location_pairs`) **or** `progressive`, never both.
  - `progressive`: `step_duration_hours > 0`, strictly increasing `steps` ending at `100`, and an explicit `calendar`. Use `calendar: change_normal_only` **only** when every production stage is `progressive` with an absolute `start_at`; if paired with a `targets` pilot stage or relative `after:` / `after_anchor:`, set `calendar: any` (avoiding `flag.cno-scope` schema errors). For `strategy: pos_region_gmv`, omit `context_kind` and never use steps in `(80, 100)`.

### 3.4 `help.md` & `release-notes.md` Checklist (`docs_quality.go` + `docs-lint` = 0 Warnings)

Include drafted `help.md` and `release-notes.md` (`publish_state: draft`) in the initial PR even on a dark create (rollouts reaching `>= 10%` require ready docs or a single-line `docs_exempt`).

- Optional YAML front matter (`---`): `audience` drawn from `[admin, budtender, gtm, inventory-manager, operator, shopper, support]`, valid `product_area`, `publish_state: draft` (and `classification`, `product`, `area`, `jira_keys: [PROJ-1234]` in `release-notes.md` front matter).
- **Product naming (`backoffice-name` rule in `docs-lint`):** Always write **`Dutchie Backoffice`** — never `"Back Office"` or `"back-office"` — anywhere in `help.md` or `release-notes.md`.
- **`help.md` must include:** (1) `>= 12` words explaining what changed (`adds`/`allows`/`can`/`enables`/`new`/`now`), (2) an explicit operator/customer audience noun (`budtenders`, `dispensary managers`, `operators`, `administrators`, `customers`), (3) **`## Before you begin` (or `## Things to know`) with at least 3 bullets** (`help-before-you-begin` rule in `docs-lint`), (4) numbered (`1. ...`) or imperative steps (`- Open ...`), and (5) `## Limitations`, `## Frequently Asked Questions (FAQ)`, and `## Troubleshooting & Support` with `>= 5` words underneath — **with zero rollout dates, percentages, or `canary`/`pilot` words in `help.md`**.
- **`release-notes.md` must include:** (1) `>= 12` words explaining what changed for operators, and (2) **explicit rollout timing** (for example `Rolling out starting December 14, 2026.`) — `docs_quality.go` (`docs.timing`) requires timing in `release-notes.md` even though `help.md` omits it.
- **Zero internal jargon or flag keys in both files (`docs.jargon` + `docs-lint`):** Never write the LaunchDarkly flag key, Jira keys (`PROJ-1234` belongs only in `release-notes.md` YAML front matter), customer names, target IDs, Slack channels (`#...-squad`), `LaunchDarkly`, `PagerDuty`, `on-call`, or `atlassian.net` URLs in doc prose.

### 3.5 PR Body Structure That Passes Both Governance & `eng-gtm-judge`

**Why naive rollout PR bodies fail `eng-gtm-judge`:**
The governance validator (`ValidateRiskAssessment`) requires `## Risk Assessment` containing the four `- **Label:**` bullets (and stops scanning at the next `#` heading), whereas `eng-gtm-judge`'s section parser only splits top-level headings — bullet labels stay inside `Risk Assessment`. A PR body with *only* `## Summary` and `## Risk Assessment` therefore:
1. Fails `monitoring` with **`0/10` (`'Monitoring' section is missing`)** because no heading matches `monitor`/`observab`/`alerting`/`detection`.
2. Matches `risk_of_inaction` against `## Risk Assessment` and fails (`<= 3/10`) if those bullets describe implementation safety rather than cost of inaction.

**Always use these exact PR body layouts** (and delete unused template blocks such as `## Documentation publication follow-up`):

#### Dark-Create PR Body (`production_rollout: []`)
```markdown
## Summary
Creates the dark feature flag and operator documentation drafts so customer profiles require a saved email address before staff enable email marketing opt-in. Production remains completely off in this pull request while lower environments are enabled for verification.
```

#### Production-Rollout PR Body (One-PR Rollout or PR 2)
- Keep the `### \`<flag-key>\` (squad \`<squad>\`)` schedule section **table-only** (no prose lines inside that `###` section, so `isTable()` skips sentence counting). Derive dates from a trusted reconciler dry run, state local + UTC timezone offsets accurately for each date, label unmeasured GMV as unknown, and never put target IDs in the table.
- Keep `## Risk Assessment` to **exactly 4 single-sentence bullets** (`4 bullets = 4 sentences`), with `Low`, `Medium`, or `High` as the first word of `Risk Level`.
- Put `## Business Risk` **above** `## Risk Assessment` (2–3 plain sentences on cost of inaction) and `## Monitoring` **below** `## Risk Assessment` (2–3 `- ` bullets with real `https://app.datadoghq.com/monitors/<id>` URLs and **zero backticks**).

```markdown
## Summary
Rolls out the email marketing opt-in requirement from a single pilot dispensary to all locations so staff enter an email address before opting a customer into marketing emails. Customer checkout and existing saved records are unaffected.

### `pos.example.feature.rollout` (squad `loyalty`)

| When (11:00 AM ET = 16:00 UTC) | Audience | How |
|---|---|---|
| Wed 2027-01-20 | Single pilot location (GMV share unknown) | Target rule (pilot stage) |
| Thu 2027-01-21 | 1% through 100% of contexts over 6 steps (24h per step; context share, not measured GMV) | Progressive standard curve (calendar: any) |

## Business Risk
Without this change, customer profiles with no email address continue appearing opted into email marketing on customer lists and segments. Marketing teams get inflated audience counts and support teams continue receiving merchant escalations about unreachable segment members.

## Risk Assessment
- **Risk Level:** Low
- **Customer & Technical Impact:** Only affects the email marketing opt-in control on customer profiles; checkout and order processing are untouched.
- **Monitoring & Go/No-Go Signals:** Halt rollout if customer profile save errors trigger https://app.datadoghq.com/monitors/12345678 during any stage soak window.
- **Rollback Plan & Data Safety:** Turning the flag off immediately restores the prior opt-in behavior with zero schema or irreversible data changes.

## Monitoring
- Watch customer profile save error rate alert https://app.datadoghq.com/monitors/12345678 during each 24-hour soak window before advancing.
- Watch customer profile latency alert https://app.datadoghq.com/monitors/87654321 and disable the flag immediately if either monitor alerts.
```

### 3.6 Reproducible 4-Gate Local Verification (Run Before Pushing)

Build the `eng-gtm` tools in a clean checkout (`bolt exec go build -o bin/reconciler ./cmd/reconciler && bolt exec go build -o bin/docs-lint ./cmd/docs-lint`) and run all four gates locally:

1. **Gate 1 — Manifest & schema validation (`0` errors, `0` warnings on your feature):**
   ```bash
   ./bin/reconciler validate --root .
   ./bin/reconciler govern route <flag-key>
   ```
2. **Gate 2 — Operator documentation lint (`0 warning(s)`):**
   ```bash
   ./bin/docs-lint features/<squad>/<slug>/help.md features/<squad>/<slug>/release-notes.md
   ```
3. **Gate 3 — Governance audit on the committed branch + PR body file:**
   ```bash
   git diff --check
   ./bin/reconciler govern audit \
     -root . -base-ref origin/main -head-ref HEAD -allow-base \
     -author <gh-login> -pr-body-file <pr-body.md> -request-reviews=false
   ```
   Confirm `Mutation Class: forward`, `Active Governance Posture: Change Normal` at every scheduled stage timestamp, `Risk Assessment: PASS`, and `Docs Readiness: PASS` (local `UNVERIFIABLE` solely due to missing `GOVERNANCE_TOKEN` team-membership lookup is expected outside CI).
4. **Gate 4 — Advisory judge (`eng-gtm-judge` / `flagctl judge`):**
   Run `eng-gtm-judge` (`diagnose` + `planChecks` or the Flux App) / `flagctl judge --file <pr-body.md>` and confirm `warning: 0`, `info: 0`, `risk.state === "checked"`, and all 10 advisory checks (`succinct`, `risk_of_inaction`, `monitoring`) in `state: "run"` with **zero score caps** (`cap === undefined`, `notes: []`). Note any schema-pin lag if `eng-gtm` HEAD uses a newer target kind (such as `region_location`) than the judge's pinned commit. Clean any untracked build outputs if needed, then push `pida/<slug>` and open the PR with `gh pr create --body-file <pr-body.md>`.
5. **Gate 5 — Post-PR `reconciler plan (dry run)` inspection (critical when adopting a pre-existing LaunchDarkly flag):**
   After opening the PR, inspect the `reconciler plan (dry run)` CI comment (`gh api repos/GetDutchie/eng-gtm/issues/<pr>/comments`). Flags manually created in the LaunchDarkly UI often default to **`production` Default rule (`fallthrough`) = `true`** while OFF (`on: false`) — which `reconciler plan` flags as:
   `WARNING - production fallthrough of <flag> currently serves true while the flag is OFF; when scheduled stage "<stage>" turns it on at <timestamp>, every context not matching a rule will receive the feature. Set the flag's on-variation to false in LaunchDarkly (flag Defaults) before then`
   Always surface this warning prominently to the user so the production Default rule (`When targeting is ON, serve`) is set to `false` **while the flag is still OFF and before the PR merges / before `start_at`**.

---

## 4. Path B — Non-Flag Jira `EC` Tickets (`ec-judge`)

Use this path **only** when the change is not an `eng-gtm`-managed LaunchDarkly flag (for example `Change: Data Task`, `Change: Migration`, `Change: Manual`, `Change: Release`, `Change: Emergency`).

1. **Inspect live EC issue metadata first** via the Flux `jira` MCP tool:
   - `GET /rest/api/3/issue/createmeta/EC/issuetypes` to pick the exact issue type.
   - `GET /rest/api/3/issue/createmeta/EC/issuetypes/<issuetypeId>` to read the current required fields and option IDs (never hardcode stale custom field IDs).
2. **Lookup real Datadog monitors** for the target service/database via Datadog MCP (`search_datadog_monitors`) or ask the user. Never invent monitor URLs.
3. **Draft every populated text field to pass `ec-judge` (`>= 8/10`):**
   - `ec-judge` runs **`succinct` on every non-empty text field** (`>= 6` words, skipping `[Blank ...]` templates). Keep **every** field to **2–3 plain-language sentences** (or **3–4 short `- ` bullets max**):
     - **Summary:** `<Change Type>: <plain action and scope> (<WORK-1234>)`
     - **Description:** 2–3 plain-language sentences stating what is broken/needed, what this change updates, and linking the work ticket/PR for code or SQL details. Never paste multi-paragraph root-cause essays, SQL scripts, class names, or endpoint paths into `Description`.
     - **Business Risk:** 2–3 plain-language sentences stating **only the negative consequences of NOT performing this change** (customer impact, inaccurate balances/reports, compliance risk, support load). Never write *"Low risk, dry-run tested"* here.
     - **Technical Risk:** 2–3 plain-language sentences on blast radius, dry-run/row-count bounds, and why normal traffic stays safe.
     - **Rollout Plan / Implementation Plan:** 3–4 short numbered steps max (one sentence per step).
     - **Rollback Plan:** 2–3 plain-language sentences explaining exact reversal (backup table restore, reversal script, or revert deploy) and verification.
     - **Monitoring and Validation Details:** 2–3 `- ` bullets containing **real `https://app.datadoghq.com/monitors/<id>` URLs** (no backticks!) plus the concrete post-execution validation check.
   - **Leave unused optional text fields empty** — never populate placeholder stubs like `1. \n 2. \n 3. ` or `TBD`/`N/A`.
4. **Show the complete field-by-field draft to the user for approval** before calling `POST /rest/api/3/issue`, then link the work ticket (`Relates`) if requested.

---

## 5. Authority & Safety Boundaries

- Judges are **advisory only** (`approval.granted: false`) and never replace `reconciler validate`, `govern audit`, CI, or human CAB/Focus/SLT approval.
- Never push to `main`/`master`/`develop`, force-push, merge governance PRs without explicit user instruction, run `reconciler --apply`, click-edit `eng-gtm` flags in LaunchDarkly, or request governance bypasses.
- Never guess owner emails, squads, rollout dates, GMV shares, or Datadog monitor IDs, and never place secrets, tokens, targeting values, or customer/store PII into manifests, PR bodies, docs, or Jira prose.
