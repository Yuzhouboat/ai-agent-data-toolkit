#!/usr/bin/env python3
"""Interactive Gmail setup. Run it in your own terminal:

    python3 scripts/gmail/setup.py [--scopes readonly compose]

Asks for the OAuth Client ID and Client Secret (the secret is typed hidden), saves them to
cred.env (mode 0600, git-ignored), then opens the Google sign-in and saves GMAIL_REFRESH_TOKEN
there too. Nothing is printed except the file path.
"""
import getpass
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import _credenv  # noqa: E402


def main():
    if not sys.stdin.isatty():
        sys.exit("Run this in an interactive terminal.")
    cur = _credenv.load()
    print(f"Credentials file: {os.path.abspath(_credenv.path())}\n")

    cid = input("Client ID" + (" [keep existing: press Enter]" if cur.get("GMAIL_CLIENT_ID") else "") + ": ").strip()
    secret = getpass.getpass("Client Secret (hidden)" + (" [Enter to keep]" if cur.get("GMAIL_CLIENT_SECRET") else "") + ": ").strip()
    updates = {}
    if cid:
        updates["GMAIL_CLIENT_ID"] = cid
    if secret:
        updates["GMAIL_CLIENT_SECRET"] = secret
    if updates:
        _credenv.upsert(updates)
        print("Saved to cred.env.")
    if not (_credenv.get("GMAIL_CLIENT_ID") and _credenv.get("GMAIL_CLIENT_SECRET")):
        sys.exit("Client ID and Client Secret are both required.")

    print("\nOpening Google sign-in. Approve access with the Gmail account you want to use...\n")
    rc = subprocess.call([sys.executable, os.path.join(HERE, "get_refresh_token.py"), "--save", *sys.argv[1:]])
    if rc == 0:
        print("\nAll set. Restart Claude Code from the project folder and run /mcp to check 'gmail'.")
    sys.exit(rc)


if __name__ == "__main__":
    main()
