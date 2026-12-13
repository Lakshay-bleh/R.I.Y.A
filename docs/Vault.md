# Your logins vault

RIYA can hold your own logins on this computer so she can log you in. Nothing leaves the machine.

## How it is kept safe

- Each login is one entry in the vault: your operating system's keyring (Secret Service on Linux, Keychain, Credential Manager). If there is no keyring, it is an encrypted file (`~/.riya/vault.enc`, Fernet = AES with an integrity check) whose key is in the keyring, a passphrase (`RIYA_VAULT_PASSPHRASE`) or a private key file.
- There is no plain list of passwords anywhere. The small index file holds site names only.
- A password is never spoken, shown in the popup, printed or written to a log. Everything RIYA logs is scrubbed first.
- `logins.get` and `logins.fill` always ask you first.

## What she does with it

- "What logins do you have?" lists sites and usernames. "Do you have my Gmail password?" says yes and the username.
- "Log me into GitHub": click the username box in the login page first, then ask. RIYA asks, types the username, Tab, the password, and stops. You press Enter. If no form has the keyboard she copies the password to the clipboard instead (cleared after a minute).

## Import your Chrome passwords (once)

1. In Chrome: Settings, Passwords, then the gear or three dots, Export passwords, and save the file.
2. In a terminal: `riya vault import-passwords <that file>`
3. RIYA loads every login, overwrites the file and deletes it, and prints how many were imported. Firefox and Edge exports work the same way. Empty your Trash if the browser kept a copy.

Running it again updates sites that are already saved and adds new ones.

## Import Google Keep

1. `pip install gkeepapi`
2. Get a Google master token for your account (the gpsoauth / gkeepapi "master token" flow: https://gkeepapi.readthedocs.io/en/latest/#obtaining-a-master-token). Use an App-specific setup you trust; the token is like a password, so never paste it into a file or a chat.
3. `riya vault import-keep --token` asks for your Google email and the token (hidden) and keeps them in the vault. Later runs only need `riya vault import-keep`.
4. Notes are saved to `~/.riya/notes/` as markdown with an index. Notes that look like logins have the password hidden in the file (the original text stays in the vault) and RIYA asks, note by note, whether to add them to the logins vault. Note contents are never printed.

If `gkeepapi` or the token is missing, the command says what to do instead of failing.
