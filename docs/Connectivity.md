# Connectivity (what works on this machine)

Ubuntu GNOME on Wayland, one laptop. Real backends: `nmcli`, `bluetoothctl`, `ip`, `ss`, `lsusb`, `udisksctl`, `lpstat`/`lp`, `scanimage`, `adb`, `ssh`, `busctl`.
Windows and macOS paths exist and are tested with fake command runners only.

| Job | How | Notes |
| --- | --- | --- |
| Wi-Fi scan / status / connect / forget | nmcli (Windows netsh, macOS networksetup) | an unknown secured network answers `needs=password`; a working password goes to the vault as `wifi:<name>` |
| Wi-Fi password and QR | `nmcli -s`, QR with `qrcode` | asks first (dangerous tool); PNG in the RIYA home folder |
| Hotspot | `nmcli dev wifi hotspot` | one radio: turning it on drops the home Wi-Fi |
| Speed test | 10 MB from speed.cloudflare.com (OVH as backup) | about 3 s |
| Bluetooth | bluetoothctl (macOS blueutil; Windows lists only) | audio switch: connect, then the sound tools move the output |
| Who is on my network | `ip neigh` after a quick UDP nudge of the /24, names from avahi or reverse DNS | `avahi-browse` is optional |
| Open ports | `ss -ltunp` | marks the ones other computers can reach |
| Public IP | api.ipify.org | asks first |
| VPN | NetworkManager (WireGuard, OpenVPN), `wg-quick` with passwordless sudo, Tailscale | `vpn.list` shows what is configured |
| USB announcements | the daemon polls `lsusb` every 3 s | off with `RIYA_NO_USB_WATCH=1` |
| Screens | GNOME display service for the list; changes need `gdctl` or X11 `xrandr` | the first layout is saved to `display-layout.json` and `display.restore` puts it back |
| Casting | SSDP + UPnP AVTransport (DLNA); Chromecast through `pychromecast` | YouTube links use the Chromecast YouTube controller |
| Phone sharing | KDE Connect, else adb, else `/dl/<token>` on the RIYA phone app | one file, one hour, an unguessable token |
| Print / scan | `lp`, `scanimage` | |
| SMB / NFS | `gio mount` / `sudo -n mount -t nfs` | asks first |
| Wake-on-LAN | UDP magic packet | needs the MAC address |
| SSH | saved hosts in `ssh_hosts.json` plus `~/.ssh/config`; `ssh -o BatchMode=yes` | run and copy ask first |
