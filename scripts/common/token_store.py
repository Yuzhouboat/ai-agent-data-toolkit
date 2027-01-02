"""Per-user OAuth storage for local filesystems on Linux and macOS."""
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import re
import stat
import tempfile
import time


def _private_file(fd):
    info = os.fstat(fd)
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o600):
        raise PermissionError("Expected an owner-only regular file (0600)")
    return info


def _version(info):
    return info.st_dev, info.st_ino, info.st_mtime_ns, info.st_ctime_ns


class TokenStore:
    def __init__(self, provider, profile=None):
        if provider not in ("slack", "zyte", "miro", "atlassian", "gmail"):
            raise ValueError("Unknown OAuth provider")
        profile = profile or os.getenv(f"{provider.upper()}_MCP_PROFILE") or "default"
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", profile):
            raise ValueError("Invalid MCP profile name")
        name = provider if profile == "default" else f"{provider}-{profile}"
        self.provider = provider
        self.path = Path.home() / ".config" / "ai-agent-data-toolkit" / f"{name}.json"
        self._cache = None

    def _directory(self):
        root = self.path.parent
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        info = root.lstat()
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid()
                or stat.S_IMODE(info.st_mode) != 0o700):
            raise PermissionError(f"Expected a private directory (0700) at {root}")

    @contextmanager
    def _locked(self):
        self._directory()
        # Lock a stable inode, since the JSON itself is replaced on each refresh.
        flags = os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK
        fd = os.open(self.path.with_suffix(".lock"), flags, 0o600)
        try:
            _private_file(fd)
            fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            os.close(fd)

    def _validate(self, record):
        if not isinstance(record, dict) or record.get("provider") != self.provider:
            raise ValueError("Unexpected credential provider")
        fields = ["client_id", "refresh_token"]
        if self.provider == "zyte":
            fields.append("issuer")
        if self.provider in ("miro", "gmail"):
            fields.append("client_secret")
        if self.provider == "gmail":
            fields.extend(("email", "scope"))
        if "access_token" in record:
            fields.append("access_token")
            if type(record.get("expires_at")) is not int or record["expires_at"] < 0:
                raise ValueError("Invalid OAuth expiry")
        for key in fields:
            value = record.get(key)
            if not isinstance(value, str) or not value.strip() or not value.isprintable():
                raise ValueError(f"Missing or invalid {key}")
        if self.provider == "gmail" and not re.fullmatch(r"[^@\s]+@[^@\s]+", record["email"]):
            raise ValueError("Invalid Gmail account")

    def _read(self):
        try:
            fd = os.open(self.path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except FileNotFoundError:
            helper = (f"hosted_login.py {self.provider}" if self.provider in ("miro", "atlassian", "gmail")
                      else f"{self.provider}_login.py")
            raise RuntimeError(f"Run setup/{helper} for this profile") from None
        with os.fdopen(fd, "rb") as src:
            version = _version(_private_file(fd))
            record = json.load(src)
        self._validate(record)
        return record, version

    @contextmanager
    def _writer(self):
        # Check that we can create a private file before spending a refresh token.
        with tempfile.NamedTemporaryFile(mode="w", dir=self.path.parent, delete=False) as dest:
            try:
                _private_file(dest.fileno())
                yield dest
                dest.flush()
                os.fsync(dest.fileno())
                os.replace(dest.name, self.path)
                directory = os.open(self.path.parent, os.O_RDONLY | os.O_DIRECTORY)
                try:
                    os.fsync(directory)
                finally:
                    os.close(directory)
            finally:
                Path(dest.name).unlink(missing_ok=True)

    def check_destination(self, replace=False):
        self._directory()
        try:
            info = self.path.lstat()
        except FileNotFoundError:
            return
        if not replace or not stat.S_ISREG(info.st_mode):
            raise FileExistsError(f"{self.path} exists. Use another profile or --replace.")
        if info.st_uid != os.getuid() or info.st_nlink != 1 or stat.S_IMODE(info.st_mode) != 0o600:
            raise PermissionError("Unsafe OAuth file. Check ownership and permissions.")

    def save(self, grant, replace=False):
        record = dict(grant, provider=self.provider)
        self._validate(record)
        with self._locked():
            self.check_destination(replace)
            with self._writer() as dest:
                json.dump(record, dest)
            self._cache = None

    def access_token(self, refresh, margin):
        self._directory()
        cached = self._cache
        if cached and cached[1] > time.time() + margin:
            # A new login or another agent's refresh invalidates the in-memory copy.
            if _version(self.path.lstat()) == cached[2]:
                return cached[0]
        with self._locked():
            record, version = self._read()
            if not record.get("access_token") or record["expires_at"] <= time.time() + margin:
                with self._writer() as dest:
                    update = refresh(record.copy())
                    if not update.get("access_token") or not update.get("refresh_token"):
                        raise ValueError("Incomplete OAuth refresh")
                    record.update(update)
                    self._validate(record)
                    if record["expires_at"] <= time.time():
                        raise ValueError("Expired OAuth refresh")
                    json.dump(record, dest)
                version = _version(self.path.lstat())
            self._cache = record["access_token"], record["expires_at"], version
            return record["access_token"]
