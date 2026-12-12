"""A self-signed certificate for the phone server (browsers need HTTPS for the
microphone and for installing the app)."""

from __future__ import annotations

import datetime
import ipaddress
import socket

from riya.paths import riya_home


def lan_ip() -> str:
    """This machine's address on the local network (no packet is sent)."""

    from riya.local.policy import allow_network

    try:
        with allow_network():
            probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            probe.connect(("10.255.255.255", 1))
            address = probe.getsockname()[0]
            probe.close()

            return address

    except OSError:
        return "127.0.0.1"


def ensure_cert(ip: str, hostname: str | None = None):
    """(cert_path, key_path), regenerated when the address changes."""

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    folder = riya_home()
    cert_path, key_path, ip_file = folder / "phone-cert.pem", folder / "phone-key.pem", folder / "phone-cert.ip"

    if cert_path.exists() and key_path.exists() and ip_file.exists() and ip_file.read_text() == ip:
        return cert_path, key_path

    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "RIYA on this computer")])
    names = [x509.DNSName("localhost"), x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]

    try:
        names.append(x509.IPAddress(ipaddress.ip_address(ip)))

    except ValueError:
        pass

    if hostname:
        names.append(x509.DNSName(hostname))

    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=825)).add_extension(x509.SubjectAlternativeName(names), False)
            .sign(key, hashes.SHA256()))
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))

    try:
        key_path.chmod(0o600)
    except OSError:
        pass

    ip_file.write_text(ip)

    return cert_path, key_path
