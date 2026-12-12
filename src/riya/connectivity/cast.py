"""Cast a video or link to a TV or speaker found on the local network.

DLNA/UPnP renderers are found with SSDP and driven with plain HTTP (no extra package). Chromecasts are found with a tiny mDNS
query (so they can be listed without any package) and played through `pychromecast` when it is installed; if it is not, the
answer says exactly that. YouTube links go through pychromecast's YouTube controller."""

from __future__ import annotations

import re
import socket
import struct
import time
import urllib.request
from urllib.parse import urlparse, parse_qs
from xml.etree import ElementTree as ET

from riya.connectivity.base import ConnError, Missing

SSDP_ADDR = ("239.255.255.250", 1900)
MSEARCH = ("M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nMAN: \"ssdp:discover\"\r\nMX: 2\r\n"
           "ST: urn:schemas-upnp-org:device:MediaRenderer:1\r\n\r\n").encode()
AVT = "urn:schemas-upnp-org:service:AVTransport:1"


def _http_get(url: str, timeout: float = 4.0) -> str:
    with urllib.request.urlopen(url, timeout=timeout) as response:
        return response.read().decode("utf-8", "replace")


def ssdp_search(seconds: float = 2.5, sock_factory=socket.socket) -> list[str]:
    """Description URLs of UPnP media renderers that answer within a couple of seconds."""

    s = sock_factory(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    urls = []

    try:
        s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
        s.settimeout(0.5)
        s.sendto(MSEARCH, SSDP_ADDR)
        end = time.monotonic() + seconds

        while time.monotonic() < end:
            try:
                data, _ = s.recvfrom(4096)
            except socket.timeout:
                continue

            m = re.search(rb"(?im)^location:\s*(\S+)", data)

            if m and m.group(1).decode() not in urls:
                urls.append(m.group(1).decode())
    except OSError:
        pass
    finally:
        s.close()

    return urls


def parse_description(xml: str, base: str) -> dict | None:
    """Name and the AVTransport control address from a UPnP device description."""

    xml = re.sub(r'\sxmlns="[^"]+"', "", xml, count=1)

    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return None

    name = root.findtext(".//device/friendlyName") or ""

    for svc in root.iter("service"):
        if (svc.findtext("serviceType") or "").startswith("urn:schemas-upnp-org:service:AVTransport"):
            ctl = svc.findtext("controlURL") or ""
            p = urlparse(base)
            control = ctl if ctl.startswith("http") else f"{p.scheme}://{p.netloc}{ctl if ctl.startswith('/') else '/' + ctl}"

            return {"kind": "dlna", "name": name or p.netloc, "control": control, "host": p.hostname}

    return None


def mdns_query(service: str = "_googlecast._tcp.local", seconds: float = 2.0, sock_factory=socket.socket) -> list[dict]:
    """Ask the network for a service by name and read the answers: {name, host, port}. Chromecasts answer with their friendly name."""

    def qname(n):
        return b"".join(bytes([len(p)]) + p.encode() for p in n.split(".")) + b"\0"

    packet = struct.pack(">HHHHHH", 0, 0, 1, 0, 0, 0) + qname(service) + struct.pack(">HH", 12, 1)
    s = sock_factory(socket.AF_INET, socket.SOCK_DGRAM)
    found = {}

    try:
        s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 255)
        s.settimeout(0.5)
        s.sendto(packet, ("224.0.0.251", 5353))
        end = time.monotonic() + seconds

        while time.monotonic() < end:
            try:
                data, addr = s.recvfrom(9000)
            except socket.timeout:
                continue

            fn = re.search(rb"fn=([^\x00-\x1f]+)", data)
            md = re.search(rb"md=([^\x00-\x1f]+)", data)

            if fn:
                found[addr[0]] = {"kind": "chromecast", "name": fn.group(1).decode("utf-8", "replace"), "host": addr[0], "port": 8009, "model": md.group(1).decode("utf-8", "replace") if md else ""}
    except OSError:
        pass
    finally:
        s.close()

    return list(found.values())


def youtube_id(url: str) -> str | None:
    p = urlparse(url)

    if p.hostname and p.hostname.endswith("youtu.be"):
        return p.path.strip("/") or None

    if p.hostname and "youtube.com" in p.hostname:
        return parse_qs(p.query).get("v", [None])[0]

    return None


class Caster:
    def __init__(self, ssdp=ssdp_search, describe=_http_get, mdns=mdns_query, post=None, chromecast=None):
        self.ssdp, self.describe, self.mdns = ssdp, describe, mdns
        self._post = post
        self._chromecast = chromecast  # injectable pychromecast module for tests

    def devices(self) -> dict:
        found = []

        for url in self.ssdp():
            try:
                d = parse_description(self.describe(url), url)
            except Exception:
                d = None

            if d and not any(x["control"] == d["control"] for x in found if x["kind"] == "dlna"):
                found.append(d)

        for d in self.mdns():
            found.append(d)

        notes = []

        if any(d["kind"] == "chromecast" for d in found) and self._pycc() is None:
            notes.append("I can see a Chromecast but pychromecast is not installed, so I cannot play on it. Install it with: pip install pychromecast")

        names = ", ".join(f"{d['name']} ({'Chromecast' if d['kind'] == 'chromecast' else 'DLNA'})" for d in found)

        return {"devices": found, "count": len(found), "notes": notes,
                "summary": (f"Found {len(found)} to cast to: {names}." if found else "I found no TVs or speakers to cast to on this network.") + (" " + notes[0] if notes else "")}

    def _pycc(self):
        if self._chromecast is not None:
            return self._chromecast

        try:
            import pychromecast

            return pychromecast
        except ImportError:
            return None

    def pick(self, name: str | None) -> dict:
        found = self.devices()["devices"]

        if not found:
            raise ConnError("I found no TVs or speakers to cast to on this network.")

        if not name or name.lower() in ("tv", "the tv", "my tv", "television"):
            tvs = found if len(found) == 1 else [d for d in found if re.search(r"tv|bravia|chromecast|roku|samsung|lg|sony", d["name"], re.I)] or found

            if len(tvs) == 1:
                return tvs[0]

            raise ConnError("Which one? I see: " + ", ".join(d["name"] for d in found) + ".")

        wanted = name.lower()
        hit = [d for d in found if wanted in d["name"].lower()]

        if len(hit) != 1:
            raise ConnError(f"No single device matches '{name}'. I see: " + ", ".join(d["name"] for d in found) + ".")

        return hit[0]

    def _soap(self, control: str, action: str, body: str) -> None:
        envelope = ('<?xml version="1.0"?><s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" s:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/"><s:Body>'
                    f'<u:{action} xmlns:u="{AVT}">{body}</u:{action}></s:Body></s:Envelope>')

        if self._post:
            self._post(control, action, envelope)

            return

        req = urllib.request.Request(control, envelope.encode(), {"Content-Type": 'text/xml; charset="utf-8"', "SOAPAction": f'"{AVT}#{action}"'})
        urllib.request.urlopen(req, timeout=8).read()

    def play(self, url: str, device: str | None = None) -> dict:
        d = self.pick(device)

        if d["kind"] == "dlna":
            from xml.sax.saxutils import escape

            self._soap(d["control"], "SetAVTransportURI", f"<InstanceID>0</InstanceID><CurrentURI>{escape(url)}</CurrentURI><CurrentURIMetaData></CurrentURIMetaData>")
            self._soap(d["control"], "Play", "<InstanceID>0</InstanceID><Speed>1</Speed>")

            return {"device": d["name"], "message": f"Playing on {d['name']}."}

        pycc = self._pycc()

        if pycc is None:
            raise Missing(f"I found {d['name']} but casting to a Chromecast needs the pychromecast package. Install it with: pip install pychromecast")

        casts, browser = pycc.get_listed_chromecasts(friendly_names=[d["name"]])

        try:
            if not casts:
                raise ConnError(f"{d['name']} did not answer.")

            cast = casts[0]
            cast.wait()
            vid = youtube_id(url)

            if vid:
                from pychromecast.controllers.youtube import YouTubeController

                yt = YouTubeController()
                cast.register_handler(yt)
                yt.play_video(vid)
            else:
                mc = cast.media_controller
                mc.play_media(url, "video/mp4")
                mc.block_until_active(10)
        finally:
            try:
                browser.stop_discovery()
            except Exception:
                pass

        return {"device": d["name"], "message": f"Playing on {d['name']}."}

    def stop(self, device: str | None = None) -> dict:
        d = self.pick(device)

        if d["kind"] == "dlna":
            self._soap(d["control"], "Stop", "<InstanceID>0</InstanceID>")

            return {"device": d["name"], "message": f"Stopped {d['name']}."}

        pycc = self._pycc()

        if pycc is None:
            raise Missing("Stopping a Chromecast needs the pychromecast package (pip install pychromecast).")

        casts, browser = pycc.get_listed_chromecasts(friendly_names=[d["name"]])

        try:
            if casts:
                casts[0].wait()
                casts[0].quit_app()
        finally:
            browser.stop_discovery()

        return {"device": d["name"], "message": f"Stopped {d['name']}."}
