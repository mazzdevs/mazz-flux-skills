---
name: flux-snowflake-tool
description: Verify, query and load mock data into Snowflake headlessly from the SNOWFLAKE_* environment variables that Flux/VAPE instances inject (SNOWFLAKE_ACCOUNT, SNOWFLAKE_USER, SNOWFLAKE_ROLE, SNOWFLAKE_WAREHOUSE, SNOWFLAKE_PRIVATE_KEY_PEM or SNOWFLAKE_PRIVATE_KEY_B64_DER) using the Rust flux-snowflake-tool. Use when a Flux/VAPE instance needs to confirm its Snowflake env vars, key format or role/warehouse wiring, run read-only queries, list objects, or load mock data, or when app queries come back empty after auth works. Not for browser SSO or the Guardian OAuth Snowflake MCP tool.
---

# Flux/VAPE Snowflake env-var connection

Headless key-pair (JWT) auth from environment variables, via [mazzdevs/flux-snowflake-tool](https://github.com/mazzdevs/flux-snowflake-tool): one static Rust binary, no Snowflake client, Python, browser login or config file. This is **not** `externalbrowser`/OS-keychain laptop SSO, and **not** the Guardian OAuth `snowflake` MCP tool.

## When to use

- Confirm that an instance's `SNOWFLAKE_*` variables are present, well-formed and accepted by Snowflake.
- Run read-only queries or list databases/schemas/tables/columns with those variables.
- Load mock data into a sandbox database (`exec`).
- Diagnose "not granted" / "JWT invalid" errors or empty app results when auth seems fine.

## Variables (names only; never print values)

| Variable | Kind | Format |
|---|---|---|
| `SNOWFLAKE_ACCOUNT` | required | Account identifier such as `<org>-<account>`; not a URL. Must be the account that holds the data you need; dev and prod are separate. |
| `SNOWFLAKE_USER` | required | Snowflake login name (often an email). |
| `SNOWFLAKE_PRIVATE_KEY_B64_DER` | key (option A) | Single-line base64 of the raw **unencrypted PKCS8 DER** bytes. Wins when both key variables are set. |
| `SNOWFLAKE_PRIVATE_KEY_PEM` | key (option B) | **Unencrypted PKCS8 PEM** (`BEGIN PRIVATE KEY`, not `ENCRYPTED` or `RSA`). Lost or `\n`-escaped line breaks are repaired with a warning. |
| `SNOWFLAKE_ROLE`, `SNOWFLAKE_WAREHOUSE` | optional | Sent with every request. A key-pair credential may be allowed fewer roles than your SSO login. |
| `SNOWFLAKE_DEV_DATABASE` | optional | Default database context for `query` and `list`; required by `--check-database`. Used as the exact, case-sensitive stored name. |

## Install

Download the archive for your platform from the [releases page](https://github.com/mazzdevs/flux-snowflake-tool/releases) once a release exists, verify it against the `.sha256` file, and put `flux-snowflake-tool` on `PATH`. No release exists yet (v0.1), so build from source with a Rust toolchain:

```bash
git clone https://github.com/mazzdevs/flux-snowflake-tool.git
cd flux-snowflake-tool && cargo build --release   # binary: target/release/flux-snowflake-tool
```

## Check the connection

```bash
flux-snowflake-tool check                   # offline: validate every variable, no network
flux-snowflake-tool check --live            # + one SELECT 1; compares role, warehouse, user
flux-snowflake-tool check --check-database  # implies --live; confirms SNOWFLAKE_DEV_DATABASE is accepted
```

Offline `check` reports every problem at once with a fix: missing, empty, quoted or multi-line values, a URL in the account, PKCS1/encrypted/EC/public keys, base64 of PEM text, two key variables holding different keypairs, near-miss names such as `snowflake_user`, and unread `SNOWFLAKE_*` variables.

**What PASS proves:** the account resolves, the key is registered to the user, and the declared role/warehouse can start a session. **It does not prove** access to any schema or table, or that the instance's apps use the same values. A privilege error on a real query is a grants question, not a connection failure.

Exit codes: `0` ok, `2` configuration/usage/refused statement, `3` Snowflake or network failure.

## Query and list (read-only)

```bash
flux-snowflake-tool query "select current_role(), current_warehouse()"
flux-snowflake-tool query - --format json --limit 500 < stmt.sql    # - reads stdin
flux-snowflake-tool list databases
flux-snowflake-tool list schemas [--database D]
flux-snowflake-tool list tables  [--database D] [--schema S]
flux-snowflake-tool list columns <database.schema.table>
```

- `query` takes one `SELECT`, `WITH`, `SHOW`, `DESCRIBE` or `EXPLAIN`; a client-side scan refuses writes, DDL, `CALL`, multiple statements, `SYSTEM$` functions and sequence `NEXTVAL`. It is a guard, not a security boundary: use a role with read privileges only.
- `--limit` 1..10000, `--timeout` 1..300 s, `--format table|json|csv`, `--database`, `--schema`. There are no `--role`/`--warehouse` flags (use the env vars) and values are returned as text.
- Only the first result partition is read. If more rows exist the output is marked PARTIAL; narrow the query or filter.
- Treat results like any Snowflake output: object names and data may be customer-sensitive.

## Load mock data (`exec`)

```bash
flux-snowflake-tool exec "insert into mock_orders values (1, 9.99)" --database MYDB --schema MYSCHEMA            # dry run
flux-snowflake-tool exec "insert into mock_orders values (1, 9.99)" --database MYDB --schema MYSCHEMA --execute
```

- **Dry run by default.** Nothing is sent until `--execute`; the dry run prints statement kind, target database and text.
- `--database` is required and never falls back to `SNOWFLAKE_DEV_DATABASE`. It is session context, not a fence: fully qualified names can reach any database the role can write to.
- **`--allow-destructive` is needed for** `DROP`, `TRUNCATE`, `CREATE OR REPLACE`, `INSERT OVERWRITE`, `UPDATE`/`DELETE` without a statement-level `WHERE`, `MERGE ... DELETE`, and `ALTER` that drops, swaps or renames.
- **Always refused:** `GRANT`, `REVOKE`, `CALL`, `COPY`, `EXECUTE`, `UNDROP`, `SYSTEM$`, `ALTER SESSION`, multiple statements, and `CREATE`/`ALTER`/`DROP` of anything but a table, view, schema or sequence.
- **Never retried.** If the outcome is unknown (network error, timeout, 408/5xx), check the data before running again.
- The scan is heuristic (`WHERE 1=1` passes); the role's grants are the real limit. Only write to a sandbox you own, using your own identity.

## Mapping into the leaflogix apps

The .NET apps do not read `SNOWFLAKE_*` directly. The dev run steps in the app repo's `bolt.yaml` build `SnowflakeSettings__*` per-connection settings (account, user, private key, role, warehouse) from the bare `SNOWFLAKE_*` variables and overwrite any such values you set yourself, so change the bare variables. `SnowflakeSettings__Databases__*` and `SnowflakeSettings__DefaultStorage` keep a value you set. A plain env var is read literally by .NET (no `\n` unescaping), which is why a base64 DER key is the safer secret format. Variable names are case-sensitive on Linux.

## Successful auth but empty app data

Auth success says nothing about row filters. App queries filter on a storage name (`_storage = '<name>'`). `SnowflakeSettings__DefaultStorage` can be ignored at runtime in VAPE dev builds, where the storage context may be renamed to an instance-specific name with no rows, so queries return empty results with no error. A `200` with empty data is a data/config question, not a permission one. Confirm the storage literal the app actually sends and run the same filter directly in Snowflake first. Changing the app's `bolt.yaml` or storage context is the app owner's call; do not patch it as a side effect of debugging, and never commit local edits. See the internal runbook "VAPE Runbook: Connecting to Real Snowflake Data" (Flux Pages).

## Failure guide

| Output | Likely cause | Action |
|---|---|---|
| `[error]` about a missing variable | Variable not injected into this instance | Set it as an instance var/secret and restart; do not export it in a shell only. |
| `[error]` about key format | PKCS1, encrypted, EC or public key, or base64 of PEM text | Regenerate as unencrypted PKCS8; prefer `SNOWFLAKE_PRIVATE_KEY_B64_DER`. |
| `390144` or HTTP 401 on `check --live` | JWT rejected: key not registered for the user, wrong account/user, or clock skew | Check the key's public half is assigned to this user and the account is right. Do not retry in a loop. |
| Session mismatch or not-granted error | Session role/warehouse/user differs from the declared env, or the credential cannot use the declared role | Ask the Snowflake admin; do not probe other roles with the instance credential. |
| `invalid identifier` | Wrong column name or session context | `list columns <db.schema.table>` first. |
| `does not exist or not authorized` | Missing grant, or the object was dropped by a clone refresh | Check grants. |
| `refused:` | The statement is not read-only (`query`) or is on the always-refused list (`exec`) | Use dbt or an authorized client. |
| `PARTIAL` in the footer | More rows than the first partition | Narrow the query or add a filter. |
| Empty output, exit 0 | Zero rows | Check filters and the database/schema context. |
| `network ...` / timeouts | Egress or DNS | Check network/WARP access. |

## Secret handling

- Enumerate variable names only, never values; run `flux-snowflake-tool check`. Never run `env`, `printenv` or `echo` on these variables.
- Keep keys in memory; do not write them to files, logs, PR text or chat.
- Use your own personal Snowflake identity for real customer data. A shared service identity passing `SELECT 1` only shows the plumbing works.
