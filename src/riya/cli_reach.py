"""`riya reach ...`: connect email, calendar and Home Assistant yourself (passwords are typed here, never spoken), and look at boards and the network."""

from __future__ import annotations

import getpass
import os
import sys

USAGE = """Usage:
  riya reach status
  riya reach mail add <address> [--preset gmail|zoho|zoho.in|outlook|yahoo] [--name N] [--imap-host H --smtp-host H] [--imap-port P --smtp-port P --smtp-security ssl|starttls|none]
  riya reach mail list | remove <name>
  riya reach calendar add <caldav-or-ics-url> [--kind caldav|ics] [--user U] [--name N]
  riya reach calendar list | remove <name>
  riya reach ha connect <url> | status | remove
  riya reach boards
  riya reach lan
The password or token is asked for here (hidden) and goes to the vault."""


def _secret(prompt: str, env: str) -> str:
    return os.environ.get(env) or getpass.getpass(prompt)


def cmd_reach(args: list[str]) -> int:
    from riya.cli_ext import _flags
    from riya.reach.store import ReachError

    found, rest = _flags(args, {"--preset", "--name", "--imap-host", "--smtp-host", "--imap-port", "--smtp-port", "--smtp-security", "--kind", "--user"}, set())
    options = {key: values[-1] for key, values in found.items()}
    area = rest[0] if rest else "status"
    action = rest[1] if len(rest) > 1 else "list"

    try:
        if area == "mail":
            from riya.reach.mail import Mail

            mail = Mail()

            if action == "add" and len(rest) > 2:
                print(mail.connect(rest[2], _secret(f"App password for {rest[2]}: ", "RIYA_MAIL_PASSWORD"), options.get("preset", ""), options.get("name", ""),
                                   options.get("imap-host", ""), options.get("smtp-host", ""), int(options.get("imap-port", 993)),
                                   int(options.get("smtp-port", 465)), options.get("smtp-security", "ssl"))["message"])
            elif action == "list":
                info = mail.accounts()
                print(info["hint"] or "\n".join(f"  {a['name']}: {a['address']} ({a['imap']})" for a in info["accounts"]))
            elif action == "remove" and len(rest) > 2:
                print(mail.disconnect(rest[2])["message"])
            else:
                print(USAGE)

                return 2

        elif area == "calendar":
            from riya.reach.agenda import Calendar

            cal = Calendar()

            if action == "add" and len(rest) > 2:
                password = _secret("Calendar password (blank for none): ", "RIYA_CAL_PASSWORD") if options.get("user") else ""
                print(cal.connect(options.get("kind", ""), rest[2], options.get("name", ""), options.get("user", ""), password)["message"])
            elif action == "list":
                print(cal.sources()["message"])
            elif action == "remove" and len(rest) > 2:
                print(cal.disconnect(rest[2])["message"])
            else:
                print(USAGE)

                return 2

        elif area == "ha":
            from riya.reach.homeassistant import HomeAssistant

            ha = HomeAssistant()

            if action == "connect" and len(rest) > 2:
                print(ha.connect(rest[2], _secret("Long-lived access token: ", "RIYA_HA_TOKEN"))["message"])
            elif action in ("status", "list"):
                print(ha.devices()["message"] if ha.connected() else "Home Assistant is not connected. Run: riya reach ha connect http://homeassistant.local:8123")
            elif action == "remove":
                print(ha.disconnect()["message"])
            else:
                print(USAGE)

                return 2

        elif area == "boards":
            from riya.reach.boards import Boards

            print(Boards().detect()["message"])

        elif area == "lan":
            from riya.reach.discover import Discovery

            print(Discovery().scan()["message"])

        elif area == "status":
            from riya.reach.agenda import Calendar
            from riya.reach.boards import Boards
            from riya.reach.homeassistant import HomeAssistant
            from riya.reach.mail import Mail

            print("Mail:     ", ", ".join(a["address"] for a in Mail().accounts()["accounts"]) or "not connected (riya reach mail add you@gmail.com)")
            print("Calendar: ", Calendar().sources()["message"])
            print("Home:     ", "connected" if HomeAssistant().connected() else "not connected (riya reach ha connect http://homeassistant.local:8123)")
            print("Boards:   ", Boards().detect()["message"])
        else:
            print(USAGE)

            return 2

    except ReachError as error:
        print(error, file=sys.stderr)

        return 1

    return 0
