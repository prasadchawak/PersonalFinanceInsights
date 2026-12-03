"""Server mode: serving the app to your home network over HTTPS.

Default (local mode): listen on 127.0.0.1 over plain HTTP; only this computer can connect; no sign-in.

Server mode starts when the host is anything other than loopback (PFI_HOST or --host). Then:
  * HTTPS only. A fresh self-signed certificate and key are generated at every start (unless you
    supply your own with PFI_TLS_CERT / PFI_TLS_KEY), and the SHA-256 fingerprint is printed so you
    can check it against what your browser shows.
  * Sign-in with a password is required (set it once with `python -m app password`).
  * Only devices on private networks may connect (home LAN, Tailscale, VPN); change with PFI_ALLOW_FROM.
  * The Host header must be one of this server's names or addresses (DNS-rebinding protection).

Settings (environment variable / command-line flag):
  PFI_HOST          --host      address to listen on, e.g. 192.168.1.50, or 0.0.0.0 for all
  PFI_PORT          --port      default 8765 locally, 443 in server mode
  PFI_SERVER_NAMES  --name      extra names for the certificate and Host check, comma-separated
  PFI_ALLOW_FROM    --allow     networks allowed to connect, comma-separated (default: private ranges)
  PFI_TLS_CERT / PFI_TLS_KEY    your own certificate and key (PEM); then nothing is generated
"""
import hashlib
import ipaddress
import os
import shutil
import socket
import ssl
import subprocess
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

LOOPBACK = {"127.0.0.1", "localhost", "::1"}
# Private and VPN ranges: home LANs, Tailscale (100.64/10), link-local, IPv6 unique-local, loopback.
PRIVATE_NETS = ["127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10",
                "169.254.0.0/16", "::1/128", "fc00::/7", "fe80::/10"]
CERT_DAYS = 397                      # browsers reject server certificates valid for longer


class ServerError(RuntimeError):
    pass


def _env(name: str) -> str | None:
    return os.environ.get(f"PFI_{name}") or os.environ.get(f"TALLY_{name}")


def _split(v: str | None) -> list[str]:
    return [x.strip() for x in (v or "").split(",") if x.strip()]


@dataclass
class Config:
    host: str = "127.0.0.1"
    port: int = 8765
    names: list[str] = field(default_factory=list)        # extra DNS names / addresses
    allow_from: list[ipaddress._BaseNetwork] = field(default_factory=list)
    cert: str | None = None
    key: str | None = None

    @property
    def server_mode(self) -> bool:
        return self.host not in LOOPBACK

    @property
    def tls(self) -> bool:
        return self.server_mode

    def addresses(self) -> list[str]:
        """Addresses this server answers on (for the certificate and the Host check)."""
        if not self.server_mode:
            return []
        if self.host in ("0.0.0.0", "::"):
            return local_addresses()
        return [self.host]

    def hostnames(self) -> list[str]:
        out = list(self.names)
        if self.server_mode:
            h = socket.gethostname()
            for n in (h, h.split(".")[0], h.split(".")[0] + ".local"):
                if n and n not in out:
                    out.append(n)
        return out

    def allowed_hosts(self) -> set[str]:
        """Values accepted in the Host header."""
        return {*LOOPBACK, "testserver", *(h.lower() for h in self.hostnames()), *self.addresses()}

    def client_allowed(self, ip: str | None) -> bool:
        if not self.server_mode:
            return True
        try:
            addr = ipaddress.ip_address((ip or "").split("%")[0])
        except ValueError:
            return False
        if getattr(addr, "ipv4_mapped", None):
            addr = addr.ipv4_mapped
        return any(addr in n for n in self.allow_from)

    def url(self) -> str:
        if not self.server_mode:
            return f"http://127.0.0.1:{self.port}"
        host = (self.names[0] if self.names else (self.addresses() or [self.host])[0])
        host = f"[{host}]" if ":" in host else host
        scheme = "https"          # this server's own address, for the start-up message
        return f"{scheme}://{host}" + ("" if self.port == 443 else f":{self.port}")


def load(host: str | None = None, port: int | None = None, names: list[str] | None = None,
         allow: list[str] | None = None) -> Config:
    """Settings from the arguments, else the environment, else the defaults."""
    host = (host or _env("HOST") or "127.0.0.1").strip()
    if host == "localhost":
        host = "127.0.0.1"
    if host not in ("0.0.0.0", "::"):
        try:
            ipaddress.ip_address(host)
        except ValueError:
            raise ServerError(f"--host must be an IP address of this machine (or 0.0.0.0 for all), not “{host}”. "
                              f"Put names in --name.")
    server = host not in LOOPBACK
    p = port or int(_env("PORT") or (443 if server else 8765))
    if not 1 <= p <= 65535:
        raise ServerError(f"Port {p} is out of range.")
    nets = []
    for n in (allow or _split(_env("ALLOW_FROM")) or PRIVATE_NETS):
        try:
            nets.append(ipaddress.ip_network(n, strict=False))
        except ValueError:
            raise ServerError(f"“{n}” isn't a network. Use forms like 192.168.1.0/24 or 100.64.0.0/10.")
    cert, key = _env("TLS_CERT"), _env("TLS_KEY")
    if bool(cert) != bool(key):
        raise ServerError("Set both PFI_TLS_CERT and PFI_TLS_KEY, or neither.")
    return Config(host=host, port=p, names=names or _split(_env("SERVER_NAMES")), allow_from=nets,
                  cert=cert, key=key)


def local_addresses() -> list[str]:
    """This machine's own addresses, without sending anything over the network."""
    out = []
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None):
            a = info[4][0].split("%")[0]
            if a not in out and not a.startswith("127."):
                out.append(a)
    except OSError:
        pass
    try:   # the address of the default route; a UDP "connect" sends no packets
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            a = s.getsockname()[0]
            if a not in out and not a.startswith("127."):
                out.insert(0, a)
    except OSError:
        pass
    return out


# ---------------------------------------------------------------- certificates

def fingerprint(cert_path: str | Path) -> str:
    der = ssl.PEM_cert_to_DER_cert(Path(cert_path).read_text())
    h = hashlib.sha256(der).hexdigest().upper()
    return ":".join(h[i:i + 2] for i in range(0, len(h), 2))


def _san(names: list[str], addresses: list[str]) -> list[tuple[str, str]]:
    seen, out = set(), []
    for n in [*names, "localhost"]:
        if n and n.lower() not in seen:
            seen.add(n.lower())
            out.append(("DNS", n))
    for a in [*addresses, "127.0.0.1"]:
        if a not in seen:
            seen.add(a)
            out.append(("IP", a))
    return out


def _with_openssl(cert: Path, key: Path, san: list[tuple[str, str]]) -> None:
    exe = shutil.which("openssl")
    if not exe:
        raise FileNotFoundError("openssl")
    ext = ",".join(f"{k}:{v}" for k, v in san)
    subprocess.run([exe, "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes",
                    "-days", str(CERT_DAYS), "-subj", "/CN=Personal Finance Insights (self-signed)",
                    "-addext", f"subjectAltName={ext}", "-addext", "basicConstraints=critical,CA:FALSE",
                    "-addext", "keyUsage=critical,digitalSignature",
                    "-addext", "extendedKeyUsage=serverAuth",
                    "-keyout", str(key), "-out", str(cert)],
                   check=True, capture_output=True, timeout=60)


def _with_cryptography(cert: Path, key: Path, san: list[tuple[str, str]]) -> None:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
    k = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Personal Finance Insights (self-signed)")])
    now = datetime.now(timezone.utc)
    alt = [x509.DNSName(v) if t == "DNS" else x509.IPAddress(ipaddress.ip_address(v)) for t, v in san]
    c = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(k.public_key())
         .serial_number(x509.random_serial_number()).not_valid_before(now - timedelta(minutes=5))
         .not_valid_after(now + timedelta(days=CERT_DAYS))
         .add_extension(x509.SubjectAlternativeName(alt), critical=False)
         .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
         .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
         .sign(k, hashes.SHA256()))
    key.write_bytes(k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                    serialization.NoEncryption()))
    cert.write_bytes(c.public_bytes(serialization.Encoding.PEM))


def generate_certificate(folder: Path, names: list[str], addresses: list[str]) -> tuple[Path, Path]:
    """Create a new self-signed certificate and private key in `folder` (replacing old ones)."""
    folder.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(folder, 0o700)
    except OSError:
        pass
    san = _san(names, addresses)
    # Write to temporary names, then swap in, so a failure never leaves a half-written pair.
    tmp = Path(tempfile.mkdtemp(dir=folder))
    cert, key = tmp / "cert.pem", tmp / "key.pem"
    old_umask = os.umask(0o077)
    try:
        try:
            _with_openssl(cert, key, san)
        except (FileNotFoundError, subprocess.CalledProcessError, subprocess.TimeoutExpired) as e:
            try:
                _with_cryptography(cert, key, san)
            except ImportError:
                detail = e.stderr.decode(errors="replace").strip()[-300:] if isinstance(
                    e, subprocess.CalledProcessError) and e.stderr else "openssl was not found"
                raise ServerError("Couldn't create a certificate: " + detail + ". Install OpenSSL (Linux: "
                                  "sudo apt install openssl), or supply your own with PFI_TLS_CERT and PFI_TLS_KEY.")
        os.chmod(key, 0o600)
        final_cert, final_key = folder / "cert.pem", folder / "key.pem"
        os.replace(key, final_key)
        os.replace(cert, final_cert)
        return final_cert, final_key
    finally:
        os.umask(old_umask)
        shutil.rmtree(tmp, ignore_errors=True)


def check_port(host: str, port: int) -> None:
    """Fail early with a helpful message if we can't listen on host:port."""
    fam = socket.AF_INET6 if ":" in host else socket.AF_INET
    s = socket.socket(fam, socket.SOCK_STREAM)
    try:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind((host, port))
    except PermissionError:
        raise ServerError(
            f"Not allowed to use port {port}. Ports below 1024 need permission on Linux. Either run once:\n"
            f"    sudo setcap 'cap_net_bind_service=+ep' \"$(readlink -f .venv/bin/python)\"\n"
            f"or use the systemd service in docs/server.md, or pick a port above 1024 (--port 8443).\n"
            f"Don't run the app as root.")
    except OSError as e:
        if e.errno in (98, 48, 10048):
            raise ServerError(f"Port {port} on {host} is already in use by another program.")
        if e.errno in (99, 49, 10049):
            raise ServerError(f"{host} isn't an address of this machine. Addresses found: "
                              f"{', '.join(local_addresses()) or 'none'} (or use 0.0.0.0 for all).")
        raise
    finally:
        s.close()
