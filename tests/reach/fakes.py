"""Tiny in-process IMAP and SMTP servers, enough for RIYA's mail tools. No real account is ever used."""

from __future__ import annotations

import re
import socketserver
import threading


def make_mail(sender="Asha <asha@example.test>", to="me@example.test", subject="Hello", body="Hi there", date="Mon, 14 Dec 2026 09:00:00 +0000", attach=None, msgid="<1@example.test>") -> bytes:
    from email.message import EmailMessage

    m = EmailMessage()
    m["From"], m["To"], m["Subject"], m["Date"], m["Message-ID"] = sender, to, subject, date, msgid
    m.set_content(body)

    if attach:
        m.add_attachment(attach[1], maintype="application", subtype="octet-stream", filename=attach[0])

    return m.as_bytes()


class _Imap(socketserver.StreamRequestHandler):
    def send(self, text: str):
        self.wfile.write(text.encode() + b"\r\n")

    def handle(self):
        box = self.server.box
        selected = None
        self.send("* OK fake IMAP ready")

        while True:
            line = self.rfile.readline()

            if not line:
                return

            text = line.decode().rstrip("\r\n")
            tag, _, rest = text.partition(" ")
            cmd, _, args = rest.partition(" ")
            cmd = cmd.upper()

            if cmd == "UID":
                sub, _, args = args.partition(" ")
                cmd = "UID " + sub.upper()

            if cmd == "CAPABILITY":
                self.send("* CAPABILITY IMAP4rev1"); self.send(f"{tag} OK done")
            elif cmd == "LOGIN":
                user, pw = [a.strip('"') for a in args.split(" ", 1)]
                ok = (user, pw) == self.server.creds
                self.send(f"{tag} OK logged in" if ok else f"{tag} NO [AUTHENTICATIONFAILED] Invalid credentials")
            elif cmd == "LIST":
                for name, flag in self.server.special.items():
                    self.send(f'* LIST ({flag}) "/" "{name}"')

                for name in box:
                    if name not in self.server.special:
                        self.send(f'* LIST (\\HasNoChildren) "/" "{name}"')

                self.send(f"{tag} OK done")
            elif cmd in ("SELECT", "EXAMINE"):
                selected = args.strip('"')

                if selected not in box:
                    self.send(f"{tag} NO no such mailbox"); selected = None

                    continue

                self.send(f"* {len(box[selected])} EXISTS"); self.send(f"{tag} OK [READ-WRITE] selected")
            elif cmd == "CREATE":
                box.setdefault(args.strip('"'), []); self.send(f"{tag} OK created")
            elif cmd == "UID SEARCH":
                items = box.get(selected, [])
                hits = [m for m in items if self._match(m, args.replace("CHARSET UTF-8 ", ""))]
                self.send("* SEARCH " + " ".join(str(m["uid"]) for m in hits)); self.send(f"{tag} OK done")
            elif cmd == "UID FETCH":
                ids, _, what = args.partition(" ")
                want = set(ids.split(","))

                for seq, m in enumerate(box.get(selected, []), 1):
                    if str(m["uid"]) not in want:
                        continue

                    flags = " ".join(sorted(m["flags"]))

                    if "HEADER.FIELDS" in what:
                        head = m["raw"].split(b"\r\n\r\n", 1)[0] + b"\r\n\r\n"
                        self.wfile.write(f"* {seq} FETCH (UID {m['uid']} FLAGS ({flags}) BODY[HEADER.FIELDS (FROM TO SUBJECT DATE MESSAGE-ID)] {{{len(head)}}}\r\n".encode() + head + b")\r\n")
                    else:
                        if "PEEK" not in what:
                            m["flags"].add("\\Seen")

                        self.wfile.write(f"* {seq} FETCH (UID {m['uid']} FLAGS ({flags}) BODY[] {{{len(m['raw'])}}}\r\n".encode() + m["raw"] + b")\r\n")

                self.send(f"{tag} OK done")
            elif cmd == "UID STORE":
                ids, op, flagtxt = args.split(" ", 2)

                for m in box.get(selected, []):
                    if str(m["uid"]) in ids.split(","):
                        fl = set(re.findall(r"\\\w+", flagtxt))
                        m["flags"] |= fl if op.startswith("+") else set()
                        m["flags"] -= fl if op.startswith("-") else set()

                self.send(f"{tag} OK stored")
            elif cmd == "UID COPY":
                ids, _, target = args.partition(" ")
                target = target.strip('"')

                if target not in box:
                    self.send(f"{tag} NO [TRYCREATE] no such mailbox"); continue

                for m in box.get(selected, []):
                    if str(m["uid"]) in ids.split(","):
                        box[target].append({"uid": len(box[target]) + 1, "raw": m["raw"], "flags": set()})

                self.send(f"{tag} OK copied")
            elif cmd == "APPEND":
                name, _, rest2 = args.partition(" ")
                size = int(re.search(r"\{(\d+)\}$", rest2).group(1))
                self.send("+ go"); data = self.rfile.read(size); self.rfile.readline()
                box.setdefault(name.strip('"'), []).append({"uid": len(box.get(name.strip('"'), [])) + 1, "raw": data, "flags": {"\\Seen"}})
                self.send(f"{tag} OK appended")
            elif cmd in ("EXPUNGE", "CLOSE"):
                if selected:
                    box[selected] = [m for m in box[selected] if "\\Deleted" not in m["flags"]]

                self.send(f"{tag} OK done")
            elif cmd == "LOGOUT":
                self.send("* BYE"); self.send(f"{tag} OK bye")

                return
            else:
                self.send(f"{tag} OK noop")

    @staticmethod
    def _match(m, crit: str) -> bool:
        if "UNSEEN" in crit and "\\Seen" in m["flags"]:
            return False

        raw = m["raw"].decode("utf-8", "replace").lower()
        head = raw.split("\r\n\r\n", 1)[0]

        for key, val in re.findall(r'(TEXT|FROM|SUBJECT|TO) "([^"]*)"', crit):
            haystack = raw if key == "TEXT" else "\n".join(l for l in head.splitlines() if l.startswith(key.lower() + ":"))

            if val.lower() not in haystack:
                return False

        return True


class _Smtp(socketserver.StreamRequestHandler):
    def send(self, text: str):
        self.wfile.write(text.encode() + b"\r\n")

    def handle(self):
        self.send("220 fake smtp"); authed, mail_from, rcpts = False, "", []

        while True:
            line = self.rfile.readline()

            if not line:
                return

            text = line.decode().rstrip("\r\n"); up = text.upper()

            if up.startswith("EHLO") or up.startswith("HELO"):
                self.send("250-fake"); self.send("250 AUTH PLAIN LOGIN")
            elif up.startswith("AUTH PLAIN"):
                import base64

                _, user, pw = base64.b64decode(text.split()[2]).decode().split("\0")
                authed = (user, pw) == self.server.creds
                self.send("235 ok" if authed else "535 bad credentials")
            elif up.startswith("MAIL FROM"):
                mail_from = text.split(":", 1)[1].strip(); rcpts = []; self.send("250 ok")
            elif up.startswith("RCPT TO"):
                rcpts.append(text.split(":", 1)[1].strip().strip("<>").split()[0].strip("<>")); self.send("250 ok")
            elif up == "DATA":
                if not authed:
                    self.send("530 auth first"); continue

                self.send("354 go"); data = b""

                while True:
                    l = self.rfile.readline()

                    if l in (b".\r\n", b""):
                        break

                    data += l

                self.server.sent.append({"from": mail_from, "to": rcpts, "data": data}); self.send("250 queued")
            elif up == "QUIT":
                self.send("221 bye")

                return
            else:
                self.send("250 ok")


class _Server(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True
    daemon_threads = True


def start_imap(user="me@example.test", password="app-pass-1234", box=None):
    server = _Server(("127.0.0.1", 0), _Imap)
    server.creds, server.box = (user, password), box if box is not None else {"INBOX": []}
    server.special = {"Trash": "\\Trash \\HasNoChildren", "Sent": "\\Sent \\HasNoChildren", "Archive": "\\Archive \\HasNoChildren"}

    for name in server.special:
        server.box.setdefault(name, [])

    threading.Thread(target=server.serve_forever, daemon=True).start()

    return server


def start_smtp(user="me@example.test", password="app-pass-1234"):
    server = _Server(("127.0.0.1", 0), _Smtp)
    server.creds, server.sent = (user, password), []
    threading.Thread(target=server.serve_forever, daemon=True).start()

    return server


def add(server, raw: bytes, mailbox="INBOX", seen=False):
    items = server.box[mailbox]
    items.append({"uid": len(items) + 1, "raw": raw.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"), "flags": {"\\Seen"} if seen else set()})
