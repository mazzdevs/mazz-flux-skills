#!/usr/bin/env python3
"""Validate Flux/VAPE SNOWFLAKE_* env vars and optionally run SELECT 1.

Compatibility fallback, not the client the Flux apps use: it signs a key-pair JWT
and calls the Snowflake SQL REST API v2 with one constant, read-only statement.
Prints only variable names, booleans and numeric error codes; never values.
"""
import base64
import hashlib
import json
import os
import re
import sys
import time

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.hashes import SHA256

REQUIRED = ("SNOWFLAKE_ACCOUNT", "SNOWFLAKE_USER")
KEY_VARS = ("SNOWFLAKE_PRIVATE_KEY_B64_DER", "SNOWFLAKE_PRIVATE_KEY_PEM")
OPTIONAL = ("SNOWFLAKE_ROLE", "SNOWFLAKE_WAREHOUSE", "SNOWFLAKE_DEV_DATABASE")

_RSA_ALGORITHM_OID = bytes.fromhex("2a864886f70d010101")
_VERSION_RE = re.compile(r"\d{1,3}(\.\d{1,3}){1,3}")
_DB_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_$]{0,254}")
_PEM_RE = re.compile(r"-----BEGIN ([A-Z ]+)-----(.*?)-----END \1-----", re.S)


class ConfigError(Exception):
    """Message is a fixed, value-free string."""


def _b64url(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def normalize_pem(text):
    """Rebuild a PEM whose newlines were lost or escaped as literal \\n."""
    text = text.replace("\\n", "\n")
    m = _PEM_RE.search(text)
    if not m:
        raise ConfigError("private key is not PEM (no BEGIN/END PRIVATE KEY lines)")
    if m.group(1) == "ENCRYPTED PRIVATE KEY":
        raise ConfigError("private key is encrypted; an unencrypted PKCS8 key is required")
    if m.group(1) != "PRIVATE KEY":
        raise ConfigError("private key is not PKCS8 (header must be PRIVATE KEY)")
    body = re.sub(r"\s+", "", m.group(2))
    lines = [body[i:i + 64] for i in range(0, len(body), 64)]
    return "\n".join([f"-----BEGIN {m.group(1)}-----", *lines, f"-----END {m.group(1)}-----", ""])


def load_private_key(env):
    """B64 DER var wins over PEM var. Only unencrypted PKCS8 RSA keys are accepted."""
    b64 = env.get(KEY_VARS[0], "").strip()
    pem = env.get(KEY_VARS[1], "").strip()
    try:
        if b64:
            source = KEY_VARS[0]
            der = base64.b64decode(re.sub(r"\s+", "", b64), validate=True)
            if _RSA_ALGORITHM_OID not in der[:40]:
                raise ConfigError("private key is not PKCS8 RSA DER")
            key = serialization.load_der_private_key(der, password=None)
        elif pem:
            source = KEY_VARS[1]
            key = serialization.load_pem_private_key(normalize_pem(pem).encode(), password=None)
        else:
            raise ConfigError("no private key variable set")
    except ConfigError:
        raise
    except TypeError:
        raise ConfigError("private key is encrypted; an unencrypted PKCS8 key is required")
    except Exception as exc:
        raise ConfigError(f"private key could not be parsed ({type(exc).__name__})")
    if not isinstance(key, rsa.RSAPrivateKey):
        raise ConfigError("private key is not RSA")
    return key, source


_HOST_RE = re.compile(r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)*")
_SUFFIX = ".snowflakecomputing.com"


def account_parts(account):
    """Return (API host, JWT account identifier) following Snowflake's SQL API rules.

    JWT identifier: uppercase; locator region/cloud suffix dropped; remaining periods
    (e.g. .global) become hyphens. Host must stay under snowflakecomputing.com.
    """
    acct = account.strip().lower()
    if acct.endswith(_SUFFIX):
        acct = acct[: -len(_SUFFIX)]
    host_label = acct.replace("_", "-")
    if not host_label or not _HOST_RE.fullmatch(host_label):
        raise ConfigError("SNOWFLAKE_ACCOUNT is not a valid account identifier")
    jwt_acct = host_label.replace(".", "-") if ".global" in host_label else host_label.split(".")[0]
    return host_label + _SUFFIX, jwt_acct.upper()


def make_jwt(key, account, user, now=None, lifetime=300):
    now = int(now if now is not None else time.time())
    _, acct = account_parts(account)
    pub = key.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    fingerprint = "SHA256:" + base64.b64encode(hashlib.sha256(pub).digest()).decode()
    qualified = f"{acct}.{user.strip().upper()}"
    header = _b64url(json.dumps({"alg": "RS256", "typ": "JWT"}).encode())
    payload = _b64url(json.dumps({
        "iss": f"{qualified}.{fingerprint}", "sub": qualified,
        "iat": now, "exp": now + lifetime}).encode())
    signature = key.sign(f"{header}.{payload}".encode(), padding.PKCS1v15(), SHA256())
    return f"{header}.{payload}.{_b64url(signature)}"


def check_env(env):
    """Return (report lines, ok). Reports presence/format only."""
    lines, ok = [], True
    for name in REQUIRED + KEY_VARS + OPTIONAL:
        lines.append(f"{name}: {'set' if env.get(name, '').strip() else 'MISSING'}")
    for name in REQUIRED:
        ok = ok and bool(env.get(name, "").strip())
    if env.get(REQUIRED[0], "").strip():
        try:
            account_parts(env[REQUIRED[0]])
            lines.append("account: valid endpoint form")
        except ConfigError as exc:
            lines.append(f"account: INVALID - {exc}")
            ok = False
    try:
        key, source = load_private_key(env)
        lines.append(f"private key: parsed RSA-{key.key_size} from {source}")
    except ConfigError as exc:
        lines.append(f"private key: INVALID - {exc}")
        ok = False
        return lines, ok
    if all(env.get(n, "").strip() for n in KEY_VARS):
        lines.append(_key_agreement(env, key, source))
    return lines, ok


def _public_fingerprint(key):
    der = key.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    return hashlib.sha256(der).digest()


def _key_agreement(env, used_key, source):
    """Compare the two key variables by public-key fingerprint; never prints either."""
    other_name = KEY_VARS[1] if source == KEY_VARS[0] else KEY_VARS[0]
    try:
        other, _ = load_private_key({k: v for k, v in env.items() if k != source})
    except ConfigError:
        return f"key variables: {other_name} is set but could not be parsed ({source} is used)"
    if _public_fingerprint(other) == _public_fingerprint(used_key):
        return "key variables: both set and the same keypair"
    return (f"key variables: WARNING both set but DIFFERENT keypairs; {source} is used, "
            f"so check which one is registered for the Snowflake user")


def run_live(env, post=None, check_database=False):
    """Single read-only SELECT round trip. Returns (report lines, ok)."""
    import requests
    post = post or requests.post
    key, _ = load_private_key(env)
    host, _ = account_parts(env["SNOWFLAKE_ACCOUNT"])
    token = make_jwt(key, env["SNOWFLAKE_ACCOUNT"], env["SNOWFLAKE_USER"])
    role = env.get("SNOWFLAKE_ROLE", "").strip()
    warehouse = env.get("SNOWFLAKE_WAREHOUSE", "").strip()
    user = env["SNOWFLAKE_USER"].strip()
    checks = [(n, expr, v) for n, expr, v in (
        ("role", "CURRENT_ROLE()", role), ("warehouse", "CURRENT_WAREHOUSE()", warehouse),
        ("user", "CURRENT_USER()", user)) if v]
    database = env.get("SNOWFLAKE_DEV_DATABASE", "").strip()
    if check_database:
        if not _DB_RE.fullmatch(database):
            raise ConfigError("SNOWFLAKE_DEV_DATABASE is missing or not a plain identifier")
        checks.append(("database", "CURRENT_DATABASE()", database))
    names = [name for name, _, _ in checks]
    body = {
        "statement": "SELECT 1, CURRENT_VERSION(), " + ", ".join(
            f"UPPER({expr}) = UPPER(?)" for _, expr, _ in checks),
        "timeout": 30,
        "bindings": {str(i): {"type": "TEXT", "value": v}
                     for i, (_, _, v) in enumerate(checks, 1)},
    }
    if check_database:
        body["database"] = database
    if role:
        body["role"] = role
    if warehouse:
        body["warehouse"] = warehouse
    headers = {
        "Authorization": f"Bearer {token}",
        "X-Snowflake-Authorization-Token-Type": "KEYPAIR_JWT",
        "Content-Type": "application/json", "Accept": "application/json",
        "User-Agent": "flux-snowflake-env/1.0",
    }
    resp = None
    for attempt in (1, 2):
        try:
            resp = post(f"https://{host}/api/v2/statements", headers=headers, json=body,
                        timeout=(10, 40), verify=True, allow_redirects=False)
        except requests.RequestException as exc:
            if attempt == 2:
                return [f"live: FAIL network {type(exc).__name__}"], False
        else:
            if resp.status_code not in (429, 500, 502, 503, 504) or attempt == 2:
                break
        time.sleep(2)
    if resp.status_code != 200:
        if 300 <= resp.status_code < 400:
            return [f"live: FAIL http={resp.status_code} redirect refused"], False
        try:
            payload = resp.json()
            code = str(payload.get("code", "unknown"))
            message = str(payload.get("message", ""))
        except (ValueError, AttributeError):
            code, message = "unparsed", ""
        code = code if re.fullmatch(r"\d{1,8}|unknown|unparsed", code) else "unparsed"
        return [f"live: FAIL http={resp.status_code} snowflake_code={code}",
                *_hint(resp.status_code, code, message)], False
    return _validate_row(resp, names)


def _validate_row(resp, names):
    """Emit PASS only for the exact expected row; never echo response values."""
    try:
        rows = resp.json()["data"]
    except (ValueError, KeyError, TypeError):
        rows = None
    ok_shape = (isinstance(rows, list) and len(rows) == 1 and isinstance(rows[0], list)
                and len(rows[0]) == 2 + len(names) and all(isinstance(v, str) for v in rows[0]))
    if not ok_shape or not _VERSION_RE.fullmatch(rows[0][1]):
        return ["live: FAIL unexpected response shape"], False
    row = rows[0]
    if row[0] != "1":
        return ["live: FAIL SELECT 1 returned an unexpected value"], False
    flags = row[2:]
    if any(f not in ("true", "false") for f in flags):
        return ["live: FAIL unexpected response shape"], False
    bad = [n for n, f in zip(names, flags) if f != "true"]
    if bad:
        return [f"live: FAIL session does not match env for: {', '.join(bad)}"], False
    scope = ("database is usable by the role; no other object check" if "database" in names
             else "auth smoke only; no object or privilege check")
    return ([f"live: PASS SELECT 1 ({scope})",
             f"server version: {row[1]}"] + [f"{n} matches env: true" for n in names]), True


_MESSAGE_HINTS = (
    ("not granted to this user", "hint: the configured role is not granted to this user"),
    ("role", "does not exist or not authorized",
     "hint: the configured role does not exist or this user cannot use it"),
    ("warehouse", "does not exist or not authorized",
     "hint: the configured warehouse does not exist or the role cannot use it"),
    ("database", "does not exist or not authorized",
     "hint: the database does not exist or the role has no USAGE on it"),
)


def _hint(status, code, message=""):
    """Fixed hints only; the server message is matched, never echoed."""
    if code == "390144" or status == 401:
        return ["hint: JWT rejected - key not registered for this user, wrong account/user, or clock skew"]
    text = message.lower()
    for *needles, hint in _MESSAGE_HINTS:
        if all(n in text for n in needles):
            return [hint]
    return []


def main(argv, env=os.environ):
    import platform
    import cryptography
    lines = [f"python {platform.python_version()}, cryptography {cryptography.__version__}"]
    cfg, ok = check_env(env)
    lines += cfg
    code = 0 if ok else 2
    if ok and ("--live" in argv or "--check-database" in argv):
        try:
            live, ok = run_live(env, check_database="--check-database" in argv)
        except ConfigError as exc:
            live, ok = [f"live: FAIL config - {exc}"], False
        lines += live
        code = 0 if ok else 3
    print("\n".join(lines))
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
