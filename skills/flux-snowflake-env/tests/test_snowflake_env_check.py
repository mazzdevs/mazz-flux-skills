import base64
import contextlib
import hashlib
import io
import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import snowflake_env_check as s  # noqa: E402

from cryptography.hazmat.primitives import serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa  # noqa: E402
from cryptography.hazmat.primitives.hashes import SHA256  # noqa: E402

KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
PKCS8 = serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8
PEM = KEY.private_bytes(*PKCS8, serialization.NoEncryption()).decode()
DER_B64 = base64.b64encode(KEY.private_bytes(
    serialization.Encoding.DER, serialization.PrivateFormat.PKCS8,
    serialization.NoEncryption())).decode()
PKCS1_PEM = KEY.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL,
                              serialization.NoEncryption()).decode()
PKCS1_DER_B64 = base64.b64encode(KEY.private_bytes(
    serialization.Encoding.DER, serialization.PrivateFormat.TraditionalOpenSSL,
    serialization.NoEncryption())).decode()
ENV = {"SNOWFLAKE_ACCOUNT": "Org-Acct", "SNOWFLAKE_USER": "svc.user@example.com",
       "SNOWFLAKE_ROLE": "SOME_ROLE", "SNOWFLAKE_WAREHOUSE": "SOME_WH"}


def b64url_decode(part):
    return base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))


class FakeResponse:
    def __init__(self, status=200, payload=None):
        self.status_code, self._payload = status, payload

    def json(self):
        if self._payload is None:
            raise ValueError
        return self._payload


class KeyFormats(unittest.TestCase):
    def test_pem(self):
        key, src = s.load_private_key({"SNOWFLAKE_PRIVATE_KEY_PEM": PEM})
        self.assertEqual(src, "SNOWFLAKE_PRIVATE_KEY_PEM")
        self.assertEqual(key.private_numbers(), KEY.private_numbers())

    def test_b64_der(self):
        key, src = s.load_private_key({"SNOWFLAKE_PRIVATE_KEY_B64_DER": DER_B64})
        self.assertEqual(src, "SNOWFLAKE_PRIVATE_KEY_B64_DER")
        self.assertEqual(key.private_numbers(), KEY.private_numbers())

    def test_b64_der_wins_when_both_set(self):
        _, src = s.load_private_key({"SNOWFLAKE_PRIVATE_KEY_PEM": PEM,
                                     "SNOWFLAKE_PRIVATE_KEY_B64_DER": DER_B64})
        self.assertEqual(src, "SNOWFLAKE_PRIVATE_KEY_B64_DER")

    def test_damaged_pem_is_repaired(self):
        for damaged in (PEM.replace("\n", " "), PEM.replace("\n", "\\n")):
            key, _ = s.load_private_key({"SNOWFLAKE_PRIVATE_KEY_PEM": damaged})
            self.assertEqual(key.private_numbers(), KEY.private_numbers())

    def test_rejections(self):
        encrypted = KEY.private_bytes(*PKCS8, serialization.BestAvailableEncryption(b"pw")).decode()
        ec_pem = ec.generate_private_key(ec.SECP256R1()).private_bytes(
            *PKCS8, serialization.NoEncryption()).decode()
        cases = {
            "missing": {},
            "blank": {"SNOWFLAKE_PRIVATE_KEY_PEM": "  "},
            "not pem": {"SNOWFLAKE_PRIVATE_KEY_PEM": "hello"},
            "bad base64": {"SNOWFLAKE_PRIVATE_KEY_B64_DER": "!!!not-base64!!!"},
            "base64 not a key": {"SNOWFLAKE_PRIVATE_KEY_B64_DER": base64.b64encode(b"abc").decode()},
            "truncated pem": {"SNOWFLAKE_PRIVATE_KEY_PEM": PEM[:200]},
            "encrypted": {"SNOWFLAKE_PRIVATE_KEY_PEM": encrypted},
            "not rsa": {"SNOWFLAKE_PRIVATE_KEY_PEM": ec_pem},
            "pkcs1 pem": {"SNOWFLAKE_PRIVATE_KEY_PEM": PKCS1_PEM},
            "pkcs1 der": {"SNOWFLAKE_PRIVATE_KEY_B64_DER": PKCS1_DER_B64},
        }
        for name, env in cases.items():
            with self.subTest(name), self.assertRaises(s.ConfigError):
                s.load_private_key(env)


class AccountRules(unittest.TestCase):
    def test_normalization(self):
        self.assertEqual(s.account_parts("Org-Acct"), ("org-acct.snowflakecomputing.com", "ORG-ACCT"))
        self.assertEqual(s.account_parts("xy12345.us-east-2.aws")[1], "XY12345")
        self.assertEqual(s.account_parts("Org_Acct")[0], "org-acct.snowflakecomputing.com")
        self.assertEqual(s.account_parts("org-acct.global")[1], "ORG-ACCT-GLOBAL")
        self.assertEqual(s.account_parts("org-acct.snowflakecomputing.com")[0],
                         "org-acct.snowflakecomputing.com")

    def test_unsafe_accounts_rejected(self):
        for bad in ("", "evil.example.com/x", "a@b", "a:443", "a b", "-a", "a..b", "a#b", "a?b",
                    "../x", "a\nb"):
            with self.subTest(bad), self.assertRaises(s.ConfigError):
                s.account_parts(bad)


class Jwt(unittest.TestCase):
    def test_claims_and_signature(self):
        token = s.make_jwt(KEY, "Org-Acct", "svc.user@example.com", now=1_700_000_000)
        header, payload, sig = token.split(".")
        self.assertEqual(json.loads(b64url_decode(header)), {"alg": "RS256", "typ": "JWT"})
        claims = json.loads(b64url_decode(payload))
        pub = KEY.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
        fp = "SHA256:" + base64.b64encode(hashlib.sha256(pub).digest()).decode()
        self.assertEqual(claims["sub"], "ORG-ACCT.SVC.USER@EXAMPLE.COM")
        self.assertEqual(claims["iss"], f"ORG-ACCT.SVC.USER@EXAMPLE.COM.{fp}")
        self.assertEqual((claims["iat"], claims["exp"]), (1_700_000_000, 1_700_000_300))
        KEY.public_key().verify(b64url_decode(sig), f"{header}.{payload}".encode(),
                                padding.PKCS1v15(), SHA256())


class CheckAndLive(unittest.TestCase):
    def env(self, **extra):
        return {**ENV, "SNOWFLAKE_PRIVATE_KEY_B64_DER": DER_B64, **extra}

    def test_check_masks_values(self):
        lines, ok = s.check_env(self.env(SNOWFLAKE_PRIVATE_KEY_PEM=PEM))
        out = "\n".join(lines)
        self.assertTrue(ok)
        for secret in (*ENV.values(), DER_B64, PEM, PEM.splitlines()[1]):
            self.assertNotIn(secret, out)

    def test_check_reports_missing_and_invalid(self):
        lines, ok = s.check_env({"SNOWFLAKE_ACCOUNT": "bad/host", "SNOWFLAKE_PRIVATE_KEY_PEM": "x"})
        out = "\n".join(lines)
        self.assertFalse(ok)
        self.assertIn("SNOWFLAKE_USER: MISSING", out)
        self.assertIn("account: INVALID", out)
        self.assertIn("private key: INVALID", out)
        self.assertNotIn("bad/host", out)

    def test_live_request_shape_and_success(self):
        row = ["1", "9.9.9", "true", "true", "true"]
        post = mock.Mock(return_value=FakeResponse(200, {"data": [row]}))
        lines, ok = s.run_live(self.env(), post=post)
        self.assertTrue(ok)
        (url,), kw = post.call_args
        self.assertEqual(url, "https://org-acct.snowflakecomputing.com/api/v2/statements")
        self.assertIs(kw["verify"], True)
        self.assertIs(kw["allow_redirects"], False)
        self.assertEqual(kw["timeout"], (10, 40))
        self.assertEqual(kw["json"]["timeout"], 30)
        self.assertEqual(kw["json"]["role"], "SOME_ROLE")
        self.assertEqual(kw["headers"]["X-Snowflake-Authorization-Token-Type"], "KEYPAIR_JWT")
        self.assertNotIn("SOME_ROLE", "\n".join(lines))

    def test_live_failures_are_sanitized(self):
        secret_msg = {"code": "390144", "message": "leaks SOME_ROLE svc.user@example.com"}
        cases = [
            (FakeResponse(401, secret_msg), "snowflake_code=390144"),
            (FakeResponse(422, {"code": "<script>"}), "snowflake_code=unparsed"),
            (FakeResponse(403, None), "snowflake_code=unparsed"),
            (FakeResponse(302, None), "redirect refused"),
            (FakeResponse(200, {"data": []}), "unexpected response shape"),
        ]
        for resp, expect in cases:
            with self.subTest(expect):
                lines, ok = s.run_live(self.env(), post=mock.Mock(return_value=resp))
                out = "\n".join(lines)
                self.assertFalse(ok)
                self.assertIn(expect, out)
                self.assertNotIn("SOME_ROLE", out)
                self.assertNotIn("example.com", out)

    def test_success_row_validation_matrix(self):
        good = ["1", "10.43.102", "true", "true", "true"]
        cases = {
            "role false": (good[:2] + ["false", "true", "true"], "role"),
            "warehouse false": (good[:3] + ["false", "true"], "warehouse"),
            "user false": (good[:4] + ["false"], "user"),
            "wrong select": (["0"] + good[1:], "unexpected value"),
            "null select": ([None] + good[1:], "unexpected response shape"),
            "null flag": (good[:2] + [None, "true", "true"], "unexpected response shape"),
            "non-boolean flag": (good[:2] + ["SYNTHETIC_UNSAFE_VALUE", "true", "true"],
                                 "unexpected response shape"),
            "unsafe version": (["1", "SYNTHETIC_UNSAFE_VALUE"] + good[2:], "unexpected response shape"),
            "numeric cell": (["1", "10.43.102", True, "true", "true"], "unexpected response shape"),
            "missing field": (good[:-1], "unexpected response shape"),
            "extra field": (good + ["true"], "unexpected response shape"),
            "empty row": ([], "unexpected response shape"),
        }
        for name, (row, expect) in cases.items():
            with self.subTest(name):
                lines, ok = s.run_live(self.env(), post=mock.Mock(
                    return_value=FakeResponse(200, {"data": [row]})))
                out = "\n".join(lines)
                self.assertFalse(ok)
                self.assertNotIn("PASS", out)
                self.assertIn(expect, out)
                self.assertNotIn("SYNTHETIC_UNSAFE_VALUE", out)
                self.assertNotIn("10.43.102", out)
        for name, payload in {"no rows": {"data": []}, "two rows": {"data": [good, good]},
                              "row not list": {"data": ["x"]}, "data missing": {},
                              "payload list": [good], "data null": {"data": None}}.items():
            with self.subTest(name):
                lines, ok = s.run_live(self.env(), post=mock.Mock(
                    return_value=FakeResponse(200, payload)))
                self.assertFalse(ok)
                self.assertEqual(lines, ["live: FAIL unexpected response shape"])

    def test_only_configured_fields_are_compared(self):
        env = {**self.env(), "SNOWFLAKE_ROLE": "", "SNOWFLAKE_WAREHOUSE": ""}
        post = mock.Mock(return_value=FakeResponse(200, {"data": [["1", "10.43.102", "true"]]}))
        lines, ok = s.run_live(env, post=post)
        self.assertTrue(ok)
        self.assertEqual(lines[-1], "user matches env: true")
        body = post.call_args.kwargs["json"]
        self.assertEqual(len(body["bindings"]), 1)
        self.assertNotIn("role", body)
        self.assertNotIn("warehouse", body)
        self.assertNotIn("CURRENT_ROLE", body["statement"])

    def test_statement_is_constant_read_only(self):
        post = mock.Mock(return_value=FakeResponse(200, {"data": [["1", "1.2.3", "true", "true", "true"]]}))
        s.run_live(self.env(), post=post)
        self.assertEqual(post.call_args.kwargs["json"]["statement"],
                         "SELECT 1, CURRENT_VERSION(), UPPER(CURRENT_ROLE()) = UPPER(?), "
                         "UPPER(CURRENT_WAREHOUSE()) = UPPER(?), UPPER(CURRENT_USER()) = UPPER(?)")

    def test_retry_is_bounded(self):
        import requests
        post = mock.Mock(side_effect=requests.ConnectionError("boom SOME_ROLE"))
        with mock.patch.object(s.time, "sleep"):
            lines, ok = s.run_live(self.env(), post=post)
        self.assertFalse(ok)
        self.assertEqual(post.call_count, 2)
        self.assertEqual(lines, ["live: FAIL network ConnectionError"])

    def test_auth_failure_not_retried(self):
        post = mock.Mock(return_value=FakeResponse(401, {"code": "390144"}))
        s.run_live(self.env(), post=post)
        self.assertEqual(post.call_count, 1)

    def test_main_exit_codes_and_no_network_without_flag(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), mock.patch.object(s, "run_live") as live:
            self.assertEqual(s.main([], env=self.env()), 0)
            self.assertEqual(s.main(["--live"], env={}), 2)
        live.assert_not_called()
        with contextlib.redirect_stdout(buf), mock.patch.object(
                s, "run_live", return_value=(["live: FAIL x"], False)):
            self.assertEqual(s.main(["--live"], env=self.env()), 3)
        with contextlib.redirect_stdout(buf), mock.patch.object(
                s, "run_live", return_value=(["live: PASS"], True)):
            self.assertEqual(s.main(["--live"], env=self.env()), 0)
        self.assertNotIn(DER_B64, buf.getvalue())


class DatabaseAndKeyChecks(unittest.TestCase):
    OTHER = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    OTHER_PEM = OTHER.private_bytes(*PKCS8, serialization.NoEncryption()).decode()

    def env(self, **extra):
        return {**ENV, "SNOWFLAKE_PRIVATE_KEY_B64_DER": DER_B64,
                "SNOWFLAKE_DEV_DATABASE": "SOME_DB", **extra}

    def test_key_agreement_same_different_unparsable_and_masked(self):
        cases = [(PEM, "same keypair"), (self.OTHER_PEM, "DIFFERENT keypairs"),
                 ("not a key", "could not be parsed")]
        for pem, expect in cases:
            with self.subTest(expect):
                lines, ok = s.check_env(self.env(SNOWFLAKE_PRIVATE_KEY_PEM=pem))
                out = "\n".join(lines)
                self.assertTrue(ok)
                self.assertIn(expect, out)
                for secret in (DER_B64, PEM, self.OTHER_PEM, "SOME_DB"):
                    self.assertNotIn(secret, out)
        lines, _ = s.check_env(self.env())
        self.assertNotIn("key variables", "\n".join(lines))

    def test_check_database_adds_one_constant_comparison(self):
        row = ["1", "9.9.9", "true", "true", "true", "true"]
        post = mock.Mock(return_value=FakeResponse(200, {"data": [row]}))
        lines, ok = s.run_live(self.env(), post=post, check_database=True)
        out = "\n".join(lines)
        self.assertTrue(ok)
        body = post.call_args[1]["json"]
        self.assertEqual(body["database"], "SOME_DB")
        self.assertIn("UPPER(CURRENT_DATABASE()) = UPPER(?)", body["statement"])
        self.assertNotIn("SOME_DB", body["statement"])
        self.assertEqual(body["bindings"]["4"]["value"], "SOME_DB")
        self.assertIn("database matches env: true", out)
        self.assertIn("database is usable by the role", out)
        self.assertNotIn("SOME_DB", out)

    def test_database_not_sent_without_flag(self):
        post = mock.Mock(return_value=FakeResponse(200, {"data": [["1", "9.9.9", "true", "true", "true"]]}))
        s.run_live(self.env(), post=post)
        self.assertNotIn("database", post.call_args[1]["json"])

    def test_check_database_requires_plain_identifier(self):
        for bad in ("", "a b", "x;DROP", 'a"b', "1abc"):
            with self.subTest(bad):
                env = self.env(SNOWFLAKE_DEV_DATABASE=bad)
                with self.assertRaises(s.ConfigError):
                    s.run_live(env, post=mock.Mock(), check_database=True)

    def test_database_mismatch_fails(self):
        row = ["1", "9.9.9", "true", "true", "true", "false"]
        lines, ok = s.run_live(self.env(), post=mock.Mock(return_value=FakeResponse(200, {"data": [row]})),
                               check_database=True)
        self.assertFalse(ok)
        self.assertIn("does not match env for: database", "\n".join(lines))

    def test_message_hints_are_fixed_text(self):
        cases = [
            ("Role 'SOME_ROLE' specified in the connect string is not granted to this user.", "not granted"),
            ("Role 'SOME_ROLE' specified in the connect string does not exist or not authorized.", "role does not exist"),
            ("Warehouse 'SOME_WH' does not exist or not authorized.", "warehouse does not exist"),
            ("Database 'SOME_DB' does not exist or not authorized.", "no USAGE"),
        ]
        for message, expect in cases:
            with self.subTest(expect):
                resp = FakeResponse(390, {"code": "123456", "message": message})
                resp.status_code = 400
                lines, ok = s.run_live(self.env(), post=mock.Mock(return_value=resp))
                out = "\n".join(lines)
                self.assertFalse(ok)
                self.assertIn(expect, out)
                for leaked in ("SOME_ROLE", "SOME_WH", "SOME_DB"):
                    self.assertNotIn(leaked, out)
        resp = FakeResponse(400, {"code": "1", "message": "unrelated failure SOME_ROLE"})
        lines, _ = s.run_live(self.env(), post=mock.Mock(return_value=resp))
        self.assertFalse(any(l.startswith("hint:") for l in lines))

    def test_main_check_database_implies_live(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), mock.patch.object(
                s, "run_live", return_value=(["live: PASS"], True)) as live:
            self.assertEqual(s.main(["--check-database"], env=self.env()), 0)
        live.assert_called_once_with(mock.ANY, check_database=True)


if __name__ == "__main__":
    unittest.main()
