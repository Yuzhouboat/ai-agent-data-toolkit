"""Tiny reader/writer for the private cred.env file (lines like: export KEY='value')."""
import os
import re

_LINE = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)=(.*)$")


def path():
    """CRED_ENV if set; else the project's cred.env (project install: scripts/gmail/../../);
    else ~/.config/ai-agent-data-toolkit/cred.env (global install)."""
    if os.environ.get("CRED_ENV"):
        return os.environ["CRED_ENV"]
    root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
    if os.path.exists(os.path.join(root, ".mcp.json")):
        return os.path.join(root, "cred.env")
    return os.path.join(os.path.expanduser("~"), ".config", "ai-agent-data-toolkit", "cred.env")


def _unquote(v):
    v = v.strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in "'\"":
        return v[1:-1]
    return v


def load():
    out = {}
    try:
        with open(path()) as f:
            for line in f:
                m = _LINE.match(line)
                if m and not line.lstrip().startswith("#"):
                    out[m.group(1)] = _unquote(m.group(2))
    except OSError:
        pass
    return out


def get(key):
    """Environment variable first, then cred.env. Empty values count as unset."""
    return os.environ.get(key) or load().get(key) or None


def upsert(updates):
    p = path()
    try:
        with open(p) as f:
            lines = f.read().splitlines()
    except OSError:
        lines = ["# Private credentials. Never commit this file."]
    remaining = dict(updates)
    for i, line in enumerate(lines):
        m = _LINE.match(line)
        if m and not line.lstrip().startswith("#") and m.group(1) in remaining:
            lines[i] = _export(m.group(1), remaining.pop(m.group(1)))
    if remaining:
        lines.append("")
        lines.append("# Gmail")
        lines += [_export(k, v) for k, v in remaining.items()]
    os.makedirs(os.path.dirname(os.path.abspath(p)), exist_ok=True)
    fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write("\n".join(lines) + "\n")
    os.chmod(p, 0o600)


def _export(k, v):
    return "export %s='%s'" % (k, v.replace("'", "'\\''"))
