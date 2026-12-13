"""`riya vault ...`: the owner's own logins (import from the browser, Google Keep notes). Passwords are typed or read hidden and never printed."""

from __future__ import annotations

import getpass
import sys

USAGE = """Usage:
  riya vault import-passwords <file.csv>   Load a Chrome/Edge/Firefox password export; the file is shredded afterwards
  riya vault import-keep [--token]         Copy Google Keep notes to ~/.riya/notes (--token saves your Keep token first)
  riya vault list                          Sites and usernames (never passwords)
  riya vault add <site> <username>         Save one login (password asked, hidden)
  riya vault remove <site>
Passwords are never shown or spoken. Steps: docs/Vault.md"""


def cmd_vault(args: list[str]) -> int:
    from riya.vault import logins

    action = args[0] if args else ""

    if action == "import-passwords":
        from riya.vault.import_passwords import ImportError_, import_csv

        files = [a for a in args[1:] if not a.startswith("--")]

        if not files:
            print("Export your passwords from Chrome first (Settings > Passwords > Export passwords), then run:\n  riya vault import-passwords <the exported .csv file>")

            return 2

        try:
            print(import_csv(files[0], keep_file="--keep" in args).summary())

            return 0

        except FileNotFoundError:
            print(f"I can't find {files[0]}.")

        except ImportError_ as error:
            print(error)

        return 1

    if action == "import-keep":
        from riya.vault import keep

        try:
            if "--token" in args:
                email = input("Your Google account email: ").strip()
                token = getpass.getpass("Keep master token (hidden): ")

                if not email or not token:
                    print("Both are needed.")

                    return 1

                keep.save_token(email, token)
                print("Saved the token in the vault.")

            client = keep.connect()

            def offer(title, parsed):
                if not sys.stdin.isatty():
                    return False

                return input(f"Note '{title}' looks like a login for {parsed['site']} ({parsed['username'] or 'no username'}). Add it to the login vault? [y/N] ").strip().lower() == "y"

            report = keep.import_notes(client, offer)

        except keep.KeepSetupError as error:
            print(error)

            return 1

        print(f"Saved {report['notes']} notes to {report['folder']}. {report['flagged']} look like they hold passwords (hidden in the files); {report['logins_added']} added to the login vault.")

        return 0

    if action == "list":
        rows = logins.list_all()

        for row in rows:
            print(f"{row['site']:<32} {row['username']}")

        if not rows:
            print("No logins saved yet. Import them: riya vault import-passwords <csv>")

        return 0

    if action == "add" and len(args) >= 3:
        password = getpass.getpass(f"Password for {args[1]} (hidden): ") if sys.stdin.isatty() else sys.stdin.readline().strip()

        if not password:
            print("No password given.")

            return 1

        print(f"Login for {args[1]} {logins.add(args[1], args[2], password)}.")

        return 0

    if action == "remove" and len(args) >= 2:
        print("Removed." if logins.delete(args[1]) else "No such login.")

        return 0

    print(USAGE)

    return 2
