---
name: flux-snowflake-env
description: Verify, troubleshoot and query a headless Snowflake key-pair connection built from the SNOWFLAKE_* environment variables that Flux/VAPE instances inject (SNOWFLAKE_ACCOUNT, SNOWFLAKE_USER, SNOWFLAKE_ROLE, SNOWFLAKE_WAREHOUSE, SNOWFLAKE_PRIVATE_KEY_PEM or SNOWFLAKE_PRIVATE_KEY_B64_DER). Use when a Flux/VAPE instance needs to confirm its Snowflake env vars, key format or role/warehouse wiring, run a read-only Snowflake query, or list databases, schemas, tables or columns with flux-snowflake-tool (check, query, list), or when app queries come back empty after auth works. Not for browser SSO or the Guardian OAuth Snowflake MCP tool.
---

# Flux/VAPE Snowflake env-var connection

Headless key-pair (JWT) auth from environment variables. This is **not** `externalbrowser`/OS-keychain laptop SSO, and **not** the Guardian OAuth `snowflake` MCP tool; those are separate paths.

## When to use

- Confirm that an instance's `SNOWFLAKE_*` variables are present, well-formed and accepted by Snowflake.
- Run a read-only query, or list databases, schemas, tables or columns, with the companion CLI `flux-snowflake-tool` (see below).
- Diagnose "not granted" / "JWT invalid" errors or empty app results when auth seems fine.

## Variables (names only; never print values)

| Variable | Kind | Format |
|---|---|---|
| `SNOWFLAKE_ACCOUNT` | required | Account identifier, e.g. `<org>-<account>` (or a locator). Must be the account that actually holds the data you need; dev and prod accounts are separate. |
| `SNOWFLAKE_USER` | required | Snowflake login name (often an email). |
| `SNOWFLAKE_PRIVATE_KEY_B64_DER` | key (option A) | Single-line base64 of the raw **unencrypted PKCS8 DER** bytes (not PEM text). Survives secret UIs that strip newlines. |
| `SNOWFLAKE_PRIVATE_KEY_PEM` | key (option B) | **Unencrypted PKCS8 PEM** (header line reads `BEGIN PRIVATE KEY`, not `BEGIN ENCRYPTED PRIVATE KEY` or `BEGIN RSA PRIVATE KEY`) with real line breaks. |
| `SNOWFLAKE_ROLE` | optional | Role used for the session. A key-pair credential may be allowed fewer roles than your interactive SSO login. |
| `SNOWFLAKE_WAREHOUSE` | optional | Warehouse for the session. |
| `SNOWFLAKE_DEV_DATABASE` | optional | Fallback database name for apps; not part of the connection itself. |

If both key variables are set, the DER variable is used first. They can hold different keys, and only a key registered on the Snowflake user will authenticate.

## Get the pinned helper (works when only this SKILL.md is installed)

The helper script and tests live in a public repository, not in the Library. Fetch them into a dedicated checkout pinned to a reviewed commit. Run this in the same shell as the commands below, because each tool call may start a fresh shell:

```bash
flux_snowflake_setup() {
  unset SKILL_DIR
  local pin=5928c3ae55612ce7c1e578592110a468c88a9eb5
  local dir="$HOME/.cache/flux-snowflake-env/$pin"
  local head status
  if [ ! -d "$dir/.git" ]; then
    git clone --quiet https://github.com/mazzdevs/mazz-flux-skills.git "$dir" &&
      git -C "$dir" -c advice.detachedHead=false checkout --quiet "$pin" || true
  fi
  # A failed git command must fail setup; an empty status from an error is not "clean".
  head=$(git -C "$dir" rev-parse HEAD 2>/dev/null) &&
    status=$(git -C "$dir" status --porcelain 2>/dev/null) &&
    [ "$head" = "$pin" ] && [ -z "$status" ] || {
    echo "helper checkout missing, unreadable, on the wrong commit or modified: stop and inspect $dir" >&2
    return 1
  }
  SKILL_DIR="$dir/skills/flux-snowflake-env"
}
flux_snowflake_setup
```

- The checkout is dedicated to this skill. Never point it at your own working copy, and never reset, switch or clean an existing directory to make the check pass.
- Do not use a floating `main`. To adopt newer helper code, review and test it, then change the `pin` in the function.
- Needs `git` and HTTPS access to github.com.
- On failure the function returns non-zero and leaves `SKILL_DIR` unset. Every command below refuses to run while `SKILL_DIR` is unset or empty, so stop and fix the checkout; do not set `SKILL_DIR` by hand.

## Safe presence and format check (offline)

```bash
python3 "${SKILL_DIR:?Run the helper setup successfully in this shell first}/scripts/snowflake_env_check.py"
```

Prints each variable as `set`/`MISSING`, whether the account is a valid endpoint form, and whether the key parses (RSA size and which variable). If both key variables are set, it also compares their public-key fingerprints and warns when they are **different keypairs** (the base64 DER variable is the one used; check which one is registered for the Snowflake user). It never prints values. Exit codes: 0 = OK, 2 = configuration/format problem, 3 = live check failed.

**Key format guarantee:** the helper accepts only unencrypted PKCS8 RSA keys. PEM must carry the `PRIVATE KEY` header (traditional `RSA PRIVATE KEY` and `ENCRYPTED PRIVATE KEY` are rejected); base64 DER must contain the PKCS8 RSA algorithm identifier near its start (PKCS1 DER is rejected). It does not check that the public half is registered on the Snowflake user; only `--live` can show that.

## Live connectivity smoke test

```bash
python3 "${SKILL_DIR:?Run the helper setup successfully in this shell first}/scripts/snowflake_env_check.py" --live
```

Requires `python3`, `cryptography` and `requests` (no Snowflake client needed). It signs a key-pair JWT in memory and sends one constant statement (`SELECT 1` plus `CURRENT_VERSION()` and role/warehouse/user comparisons against the env) to the Snowflake SQL REST API v2 using the **declared** role and warehouse. It is a compatibility fallback, not the client the apps use. To run real queries with the same env vars, use the companion CLI below.

Properties: HTTPS to `<account>.snowflakecomputing.com` only (account string is validated), certificate verification on, redirects refused, 10 s connect / 40 s read timeout plus a 30 s statement timeout, at most one retry for network errors/429/5xx and none for auth failures, output limited to fixed text, a validated version string and numeric codes.

PASS is printed only when the response is exactly one row with `1`, a well-formed version and `true` for every configured role/warehouse/user comparison (unset variables are not compared). A `false`, NULL, missing, extra or malformed field fails with exit 3 and no response values are echoed.

### Optional database access check

```bash
python3 "${SKILL_DIR:?Run the helper setup successfully in this shell first}/scripts/snowflake_env_check.py" --check-database
```

Implies `--live` and adds one more comparison: the same single statement is sent with `SNOWFLAKE_DEV_DATABASE` as the request's database context and checks that `CURRENT_DATABASE()` matches it. The name must be a plain identifier (letters, digits, `_`, `$`) and is sent as a request field, never spliced into SQL. The SQL API treats that field as case-sensitive context, so use the name exactly as Snowflake stores it. This checks the session context only; it is not a grant audit. The PASS line wording "usable by the role" is shorthand for that.

**What PASS proves.** Default `--live`: the account resolves, the key is registered to the user, and the declared role/warehouse can start a session. It checks no database, schema or table. With `--check-database`: additionally, Snowflake accepted the requested database as the session context and `CURRENT_DATABASE()` matches `SNOWFLAKE_DEV_DATABASE`. Neither mode shows which privileges the role holds, whether any schema, table or data is readable, user OAuth consent, or that the instance's apps pick up the same values. Missing-object or privilege errors on real queries are not connection failures; check grants separately.

## Companion CLI: flux-snowflake-tool

[mazzdevs/flux-snowflake-tool](https://github.com/mazzdevs/flux-snowflake-tool) is a static Rust CLI built on the same env vars, key rules and JWT scheme as this skill. It validates the variables with specific errors, runs the live check, runs read-only queries and lists what the role can see. It needs no Python, Snowflake client or build step. Use it once the env check passes.

### Install a pinned release

Download a tagged release and verify it against the checksum pinned here before running anything from it. Run this in the same shell as the commands below, because each tool call may start a fresh shell. It fails closed: `FST` stays unset on any problem, and it refuses to run until a checksum is pinned for your platform.

Trust comes only from the pinned archive checksum. The cache keeps the verified archive, and every run re-checks it and extracts a fresh binary from it, so a binary or archive that was swapped in the cache is never executed. A failed download or extraction leaves an existing valid install alone.

```bash
flux_snowflake_tool_setup() {
  unset FST
  local version=v0.1.0 platform sum
  case "$(uname -s)-$(uname -m)" in
    Linux-x86_64) platform=linux-x86_64; sum=RELEASE_SHA256_LINUX_X86_64 ;;
    Linux-aarch64) platform=linux-aarch64; sum=RELEASE_SHA256_LINUX_AARCH64 ;;
    Darwin-arm64) platform=macos-aarch64; sum=RELEASE_SHA256_MACOS_AARCH64 ;;
    *) echo "unsupported platform: $(uname -s)-$(uname -m)" >&2; return 1 ;;
  esac
  [[ $sum =~ ^[0-9a-f]{64}$ ]] || { echo "no pinned checksum for $platform: do not install" >&2; return 1; }
  local base="$HOME/.cache/flux-snowflake-tool"
  local dir="$base/$version-$platform"
  local name="flux-snowflake-tool-$version-$platform.tar.gz"
  local stage
  mkdir -p "$dir" && stage=$(mktemp -d "$base/.stage.XXXXXX") || { echo "cannot create a private staging directory under $base" >&2; return 1; }
  _fst_sha() { (sha256sum "$1" 2>/dev/null || shasum -a 256 "$1" 2>/dev/null) | cut -d' ' -f1; }
  if [ "$(_fst_sha "$dir/$name")" != "$sum" ]; then
    curl --proto '=https' --tlsv1.2 -fsSL --connect-timeout 10 --max-time 120 -o "$stage/$name" \
      "https://github.com/mazzdevs/flux-snowflake-tool/releases/download/$version/$name" &&
      [ "$(_fst_sha "$stage/$name")" = "$sum" ] &&
      mv -f "$stage/$name" "$dir/$name" || {
      rm -rf "$stage"
      unset -f _fst_sha
      echo "download or checksum failed; nothing was installed or run" >&2
      return 1
    }
  fi
  [ "$(tar -tzf "$dir/$name" 2>/dev/null)" = "flux-snowflake-tool" ] &&
    tar -xzf "$dir/$name" -C "$stage" flux-snowflake-tool &&
    chmod 0755 "$stage/flux-snowflake-tool" &&
    mv -f "$stage/flux-snowflake-tool" "$dir/flux-snowflake-tool" || {
    rm -rf "$stage"
    unset -f _fst_sha
    echo "verified archive did not unpack to exactly one flux-snowflake-tool binary" >&2
    return 1
  }
  rm -rf "$stage"
  unset -f _fst_sha
  local reported
  reported=$("$dir/flux-snowflake-tool" --version 2>/dev/null) && [ "$reported" = "flux-snowflake-tool ${version#v}" ] || {
    echo "the verified binary did not report version ${version#v}" >&2
    return 1
  }
  FST="$dir/flux-snowflake-tool"
}
flux_snowflake_tool_setup
```

- Do not use a floating "latest" download. To adopt a newer release, review it and change `version` and the checksums here.
- Needs `curl`, `tar` and HTTPS access to github.com. Downloads stop after 10 s without a connection or 120 s in total, and staging lives under `$HOME/.cache`, not a shared temp directory.

### Use

Run only the operation the user asked for; the commands below are alternatives, not a sequence.

```bash
"${FST:?Run flux_snowflake_tool_setup successfully in this shell first}" check                    # offline: every variable, each problem with a fix, no network
"${FST:?Run flux_snowflake_tool_setup successfully in this shell first}" check --check-database   # + live SELECT 1 and the database context
"${FST:?Run flux_snowflake_tool_setup successfully in this shell first}" query "select current_role()" --format json
"${FST:?Run flux_snowflake_tool_setup successfully in this shell first}" list tables --database MYDB --schema MYSCHEMA
```

Exit codes: `0` ok, `2` configuration, usage or refused statement, `3` Snowflake or network failure. `check` diagnostics name the variable and give a fix and never print a variable value. `query` and `list` print query results, and show a sanitized, truncated server message when a statement fails, so their output can contain object names and data.

### Limits and safety

- `query` runs one `SELECT`, `WITH`, `SHOW`, `DESCRIBE` or `EXPLAIN` statement. The client-side guard also refuses writes, DDL, `CALL`, `SYSTEM$` functions and sequence `NEXTVAL`, but it is **not a security boundary**: it cannot see side effects of user-defined or external functions. The role's grants are the real limit.
- Output is capped (`--limit`, default 100, max 10000) and only the first result partition is read. When the server reports more rows, the output says PARTIAL; do not treat such a result as complete.
- `SNOWFLAKE_DEV_DATABASE` is used as the exact, case-sensitive stored name. `--database` and `--schema` take plain or double-quoted names.
- A malformed `SNOWFLAKE_PRIVATE_KEY_PEM` is reported as an error even when the DER variable is valid, which is stricter than the Python helper above.
- Query output can contain customer-sensitive object names or data; keep it out of PRs, logs and chat unless the task needs it.

## Mapping into the leaflogix apps

The .NET apps do not read `SNOWFLAKE_*` directly. The dev run steps in the app repo's `bolt.yaml` build `SnowflakeSettings__*` per-connection settings (account, user, private key, role, warehouse) from the bare `SNOWFLAKE_*` variables and overwrite any `SnowflakeSettings__*` values of those kinds you set yourself, so change the bare `SNOWFLAKE_*` variables. `SnowflakeSettings__Databases__*` and `SnowflakeSettings__DefaultStorage` keep a value you set. A plain env var is read literally by .NET (no `\n` unescaping), which is why a base64 DER key is the safer secret format. Environment variable names are case-sensitive on Linux; confirm the exact casing your instance uses.

## Successful auth but empty app data

Auth success says nothing about row filters. App queries filter on a storage name (`_storage = '<name>'`). `SnowflakeSettings__DefaultStorage` can be ignored at runtime in VAPE dev builds, where the storage context may be renamed to an instance-specific name that has no rows, so queries return empty results with no error. A `200` with empty data is a data/config question, not a permission one. Confirm the storage literal the app actually sends, and run the same filter directly in Snowflake first. Changing the app's `bolt.yaml` or storage context is the app owner's call; do not patch it as a side effect of debugging, and never commit local edits. See the internal runbook "VAPE Runbook: Connecting to Real Snowflake Data" (Flux Pages) for the owner-approved procedure.

## Failure guide

| Output | Likely cause | Action |
|---|---|---|
| `MISSING` | Variable not injected into this instance | Set it as an instance var/secret and restart; do not export it in a shell only. |
| `private key: INVALID - not PEM` / `not PKCS8` / `could not be parsed` | Newlines lost, wrong format, base64 of PEM text instead of DER | Prefer `SNOWFLAKE_PRIVATE_KEY_B64_DER`. The check repairs collapsed or `\n`-escaped PEM, but apps may not. |
| `INVALID - encrypted` | Passphrase-protected key | Export an unencrypted PKCS8 key. |
| `http=401 snowflake_code=390144` | JWT rejected: key not registered for the user, wrong account/user, or clock skew | Check the key's public half is assigned to this user and the account is correct. Do not retry in a loop. |
| `session does not match env for: ...` or a not-granted error | Session role/warehouse/user differs from the declared env, or the credential cannot use the declared role | Ask the Snowflake admin; do not probe other roles with the instance credential. |
| `hint: the configured role is not granted...` / `role does not exist...` | Server message said the role is missing or not granted to this user | Ask the Snowflake admin to grant it; do not try other roles. |
| `hint: ... warehouse does not exist...` / `... database ... no USAGE` | The server rejected the warehouse or database context: missing, or the role cannot use it | Check the declared name and grants with the Snowflake admin. |
| `network ...` / timeouts | Egress or DNS | Check network/WARP access. |

## Secret handling

- Enumerate variable names only, never values: `python3 -c "import os; print(sorted(k for k in os.environ if k.upper().startswith('SNOWFLAKE')))"`, or run the check script. Never run `env`, `printenv` or `echo` on these variables.
- Keep keys in memory; do not write them to files, logs, PR text or chat. If a temp file is unavoidable, use mode 0600 under `$HOME` and delete it.
- Use your own personal Snowflake identity for real customer data. A shared service identity passing `SELECT 1` only shows the plumbing works.

## Tests

```bash
python3 -m unittest discover -s "${SKILL_DIR:?Run the helper setup successfully in this shell first}/tests" -v
```

Offline: key-variable agreement, `--check-database` request shape and identifier validation, message hints, PEM, base64 DER, damaged PEM, malformed/missing/encrypted/PKCS1/non-RSA keys, a response-row validation matrix (false comparisons, wrong `SELECT 1`, NULL, malformed or unexpected fields), exit codes, account normalization and unsafe-account rejection, JWT claims and signature, request hardening, error sanitization and masking.

The installer harness `tests/test_tool_setup.sh` is not part of the pinned helper checkout above, so `SKILL_DIR` does not contain it. It lives only in the repository at skills/flux-snowflake-env/tests/; run it from a reviewed checkout of `mazzdevs/mazz-flux-skills`, never by fetching a floating `main`. It checks the `flux_snowflake_tool_setup` function above offline (no network or credentials): placeholder and wrong-pin refusal, tampered cached binary or archive, tampered download, extra archive members, non-zero or wrong `--version`, curl timeouts and the `shasum` fallback. It takes an optional path to a SKILL.md and replaces every checksum pin with its own fixtures, so it works with placeholders or real pins. It has only been run on Linux.
