"""Offline checks of the shared on-disk credential store."""
from concurrent.futures import ProcessPoolExecutor
import json
import multiprocessing
import os
from pathlib import Path
import stat
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts" / name) for name in ("common", "zyte")] + [str(ROOT / "setup")]
from token_store import TokenStore
import headers
import zyte_login

GRANT = dict(client_id="client", refresh_token="once")


def concurrent_request(home):
    os.environ["HOME"] = home
    def renew(grant):
        with (Path(home) / "calls").open("a") as log:
            log.write(grant["refresh_token"] + "\n")
        time.sleep(0.1)
        return dict(access_token="fresh", refresh_token="next", expires_at=int(time.time()) + 3600)
    return TokenStore("slack", "default").access_token(renew, 300)


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.home = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, {"HOME": self.home, "SLACK_MCP_PROFILE": "",
                                                 "ZYTE_MCP_PROFILE": ""}))
        self.store = TokenStore("slack")
        self.path = self.store.path
        self.store.save(GRANT)

    def test_parallel_and_restart(self):
        with ProcessPoolExecutor(3, mp_context=multiprocessing.get_context("spawn")) as pool:
            self.assertEqual(list(pool.map(concurrent_request, [self.home] * 3)), ["fresh"] * 3)
        self.assertEqual((Path(self.home) / "calls").read_text(), "once\n")
        self.assertEqual(self.store.access_token(None, 300), "fresh")
        self.assertEqual(stat.S_IMODE(self.path.parent.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(self.path.with_suffix(".lock").stat().st_mode), 0o600)
        self.assertEqual(json.loads(self.path.read_text())["refresh_token"], "next")

    def test_cache_and_renewal(self):
        def renew(grant):
            return dict(access_token=grant["refresh_token"], refresh_token="next", expires_at=2000)
        with patch("time.time", return_value=1000):
            self.assertEqual(self.store.access_token(renew, 300), "once")
            with patch.object(self.store, "_read", side_effect=AssertionError):
                self.assertEqual(self.store.access_token(None, 300), "once")
        with patch("time.time", return_value=1750):
            self.assertEqual(self.store.access_token(renew, 300), "next")
            TokenStore("slack").save(dict(GRANT, access_token="other", expires_at=4000), replace=True)
            self.assertEqual(self.store.access_token(None, 300), "other")

    def test_invalid_profile_and_isolation(self):
        for name in ("../evil", "x/y", ".."):
            with self.assertRaises(ValueError):
                TokenStore("slack", name)
        other = TokenStore("slack", "other")
        other.save(dict(GRANT, refresh_token="second"))
        self.assertNotEqual(self.path, other.path)
        with self.assertRaises(FileExistsError):
            self.store.save(GRANT)

    def test_hosted_profiles_are_bound_to_one_service(self):
        miro = TokenStore("miro", "work")
        atlassian = TokenStore("atlassian", "work")
        self.assertNotEqual(miro.path, atlassian.path)
        with self.assertRaisesRegex(ValueError, "client_secret"):
            miro.save(GRANT)
        with self.assertRaisesRegex(RuntimeError, "hosted_login.py miro"):
            miro.access_token(None, 60)
        miro.save(dict(GRANT, client_secret="local"))
        miro.path.rename(atlassian.path)
        refresh = Mock()
        with self.assertRaisesRegex(ValueError, "provider"):
            atlassian.access_token(refresh, 60)
        refresh.assert_not_called()

    def test_failed_renewal_and_replace_preserve_file(self):
        before = self.path.read_bytes()
        for fn in (Mock(side_effect=RuntimeError), Mock(return_value={})):
            with self.assertRaises((RuntimeError, ValueError)):
                self.store.access_token(fn, 300)
        with patch("os.replace", side_effect=OSError), self.assertRaises(OSError):
            self.store.save(dict(GRANT, refresh_token="other"), replace=True)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(len(list(self.path.parent.iterdir())), 2)

    def test_reject_unsafe_files_before_exchange(self):
        refresh = Mock()
        self.path.chmod(0o644)
        with self.assertRaises(PermissionError):
            self.store.access_token(refresh, 300)
        self.path.chmod(0o600)
        self.path.parent.chmod(0o755)
        with self.assertRaises(PermissionError):
            self.store.access_token(refresh, 300)
        self.path.parent.chmod(0o700)
        self.path.unlink()
        self.path.symlink_to(Path(self.home) / "other")
        with self.assertRaises(OSError):
            self.store.access_token(refresh, 300)
        self.path.unlink()
        with self.assertRaises(RuntimeError):
            self.store.access_token(refresh, 300)
        refresh.assert_not_called()

    def test_zyte_setup_and_renewal(self):
        issuer = "https://auth.app.zyte.com/v1/apps/agentic/test/issuer"
        def sign_in(*args, **kwargs):
            entry = dict(GRANT, server_name="zyte-transfer", server_url=zyte_login.URL,
                         issuer=issuer, access_token="initial", expires_at=1900000000000)
            (kwargs["cwd"] / ".credentials.json").write_text(json.dumps({"one": entry}))
        with patch("subprocess.run", side_effect=sign_in), patch("builtins.print"):
            zyte_login.login()
        store = TokenStore("zyte")
        self.assertEqual(json.loads(store.path.read_text())["expires_at"], 1900000000)
        meta = dict(issuer=issuer, token_endpoint=issuer.replace(".com/", ".com/oauth2/") + "/token")
        with (patch("headers.fetch", side_effect=[meta, dict(access_token="fresh", expires_in=600)]),
              patch("time.time", return_value=1900000001)):
            self.assertEqual(store.access_token(headers.refresh, 30), "fresh")
        self.assertEqual(json.loads(store.path.read_text())["refresh_token"], "once")
        self.assertEqual(json.loads(self.path.read_text())["refresh_token"], "once")


if __name__ == "__main__":
    unittest.main()
