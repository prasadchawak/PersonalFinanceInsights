"""Server mode: HTTPS certificate, sign-in, sessions, allowed networks and hosts. All local, no network."""
import os
import shutil
import socket
import ssl
import stat
import subprocess
import tempfile
from pathlib import Path

import pytest

HOST = "192.168.1.50"
PASSWORD = "correct horse battery"


def _reload(monkeypatch, **env):
    tmp = tempfile.mkdtemp()
    monkeypatch.setenv("PFI_DATA_DIR", tmp)
    monkeypatch.setenv("PFI_DB", os.path.join(tmp, "t.db"))
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    import importlib
    from app import backup, db, main, orgs
    importlib.reload(db)
    importlib.reload(orgs)
    importlib.reload(backup)
    importlib.reload(main)
    return main


@pytest.fixture()
def srv(monkeypatch):
    main = _reload(monkeypatch, PFI_HOST=HOST, PFI_SERVER_NAMES="homelab.lan")
    from app import auth
    auth.set_password(PASSWORD)
    from fastapi.testclient import TestClient
    with TestClient(main.app, base_url=f"https://{HOST}", client=("192.168.1.20", 50000),
                    follow_redirects=False) as c:
        yield c


def sign_in(c, pw=PASSWORD, nxt="/"):
    return c.post("/login", data={"password": pw, "next": nxt})


# ---------------------------------------------------------------- sign-in

def test_everything_needs_sign_in(srv):
    r = srv.get("/transactions?q=x")
    assert r.status_code == 303 and r.headers["location"] == "/login?next=/transactions%3Fq%3Dx"
    assert srv.post("/accounts", data={"name": "X"}).status_code == 401
    assert srv.get("/static/style.css").status_code == 200
    assert "Password" in srv.get("/login").text


def test_sign_in_cookie_and_sign_out(srv):
    r = sign_in(srv, nxt="/budgets")
    assert r.status_code == 303 and r.headers["location"] == "/budgets"
    cookie = r.headers["set-cookie"]
    assert "pfi_session=" in cookie and "HttpOnly" in cookie and "Secure" in cookie and "samesite=lax" in \
        cookie.lower()
    page = srv.get("/")
    assert page.status_code == 200 and 'href="/devices"' in page.text and "local only" not in page.text
    assert "this device" in srv.get("/devices").text
    assert "strict-transport-security" not in page.headers      # see the comment in main.py
    srv.post("/logout")
    assert srv.get("/").status_code == 303


def test_wrong_password_and_lockout(srv):
    for _ in range(5):
        r = sign_in(srv, "nope")
        assert "Wrong+password" in r.headers["location"] or "Wrong%20password" in r.headers["location"]
    r = sign_in(srv)                                    # right password, but this address is locked out
    assert "Too%20many" in r.headers["location"]
    assert srv.get("/").status_code == 303


def test_next_cannot_leave_the_app(srv):
    for bad in ("//evil.example/x", "https://evil.example", "/\\evil.example"):
        assert sign_in(srv, nxt=bad).headers["location"] == "/"
        srv.post("/logout")


def test_session_expiry_password_change_and_other_devices(srv):
    from fastapi.testclient import TestClient
    from app import auth, main
    sign_in(srv)
    with TestClient(main.app, base_url=f"https://{HOST}", client=("192.168.1.21", 1), follow_redirects=False) as phone:
        sign_in(phone)
        assert phone.get("/").status_code == 200
        assert len(auth.sessions()) == 2
        srv.post("/devices/signout-others")
        assert phone.get("/").status_code == 303 and srv.get("/").status_code == 200
    with auth.connect() as c:
        c.execute("UPDATE sessions SET last_seen = '2000-01-01T00:00:00Z'")
    assert srv.get("/").status_code == 303            # idle too long
    sign_in(srv)
    auth.set_password("another long password")
    assert srv.get("/").status_code == 303            # changing the password signs everyone out
    assert not auth.verify_password(PASSWORD) and auth.verify_password("another long password")
    with pytest.raises(ValueError):
        auth.set_password("short")


# ---------------------------------------------------------------- networks, hosts, CSRF

def test_only_private_networks_and_known_hosts(srv):
    from fastapi.testclient import TestClient
    from app import main
    with TestClient(main.app, base_url=f"https://{HOST}", client=("8.8.8.8", 1), follow_redirects=False) as outside:
        assert outside.get("/login").status_code == 403
    with TestClient(main.app, base_url=f"https://{HOST}", client=("100.101.102.103", 1),
                    follow_redirects=False) as tailscale:
        assert tailscale.get("/login").status_code == 200
    assert srv.get("/login", headers={"host": "evil.example"}).status_code == 403
    assert srv.get("/login", headers={"host": "homelab.lan"}).status_code == 200
    assert srv.get("/login", headers={"host": f"{HOST}:443"}).status_code == 200
    sign_in(srv)
    assert srv.post("/accounts", data={"name": "A", "type": "checking", "opening": "0"},
                    headers={"origin": "https://evil.example"}).status_code == 403
    assert srv.post("/accounts", data={"name": "A", "type": "checking", "opening": "0"},
                    headers={"origin": f"https://{HOST}"}).status_code == 303
    assert srv.post("/accounts", data={"name": "B", "type": "checking", "opening": "0"},
                    headers={"sec-fetch-site": "cross-site"}).status_code == 403


def test_custom_allow_list(monkeypatch):
    main = _reload(monkeypatch, PFI_HOST=HOST, PFI_ALLOW_FROM="192.168.1.0/24")
    from fastapi.testclient import TestClient
    with TestClient(main.app, base_url=f"https://{HOST}", client=("192.168.2.9", 1), follow_redirects=False) as c:
        assert c.get("/login").status_code == 403
    with TestClient(main.app, base_url=f"https://{HOST}", client=("192.168.1.9", 1), follow_redirects=False) as c:
        assert c.get("/login").status_code == 200


def test_local_mode_has_no_sign_in(monkeypatch):
    main = _reload(monkeypatch)
    from fastapi.testclient import TestClient
    with TestClient(main.app, follow_redirects=False) as c:
        assert c.get("/").status_code == 200 and "local only" in c.get("/").text
        assert c.get("/login").headers["location"] == "/"
        assert c.get("/", headers={"host": HOST}).status_code == 403


# ---------------------------------------------------------------- settings and certificates

def test_config_validation():
    from app import server
    c = server.load(HOST)
    assert c.server_mode and c.port == 443 and c.url() == f"https://{HOST}"
    assert server.load(HOST, 8443, ["homelab.lan"]).url() == "https://homelab.lan:8443"
    assert not server.load().server_mode and server.load().port == 8765
    for bad in (dict(host="homelab.lan"), dict(host=HOST, allow=["nonsense"]), dict(host=HOST, port=70000)):
        with pytest.raises(server.ServerError):
            server.load(**bad)


def test_config_cert_and_key_both_needed(monkeypatch):
    from app import server
    monkeypatch.setenv("PFI_TLS_CERT", "/x/cert.pem")
    with pytest.raises(server.ServerError):
        server.load(HOST)


def _loopback_works() -> bool:
    """False only in sandboxes with networking switched off (even loopback down)."""
    try:
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            s.listen()
            with socket.create_connection(s.getsockname(), timeout=1):
                return True
    except OSError:
        return False


needs_loopback = pytest.mark.skipif(not _loopback_works(), reason="no working loopback interface here")


def _cert_text(path):
    return subprocess.run(["openssl", "x509", "-in", str(path), "-noout", "-text"], capture_output=True,
                          text=True, check=True).stdout


@pytest.mark.skipif(not shutil.which("openssl"), reason="openssl not installed")
def test_certificate_is_new_each_start_and_matches_names():
    from app import server
    d = Path(tempfile.mkdtemp())
    cert, key = server.generate_certificate(d, ["homelab.lan"], [HOST])
    text = _cert_text(cert)
    assert "DNS:homelab.lan" in text and f"IP Address:{HOST}" in text and "TLS Web Server Authentication" in text
    assert "CA:FALSE" in text
    assert stat.S_IMODE(os.stat(key).st_mode) == 0o600
    fp1 = server.fingerprint(cert)
    assert len(fp1) == 95 and fp1.count(":") == 31
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(cert, key)                  # the pair really belongs together
    server.generate_certificate(d, ["homelab.lan"], [HOST])
    assert server.fingerprint(cert) != fp1
    assert sorted(p.name for p in d.iterdir()) == ["cert.pem", "key.pem"]     # no temp files left behind


def test_certificate_without_openssl_uses_cryptography(monkeypatch):
    pytest.importorskip("cryptography")
    from app import server
    monkeypatch.setattr(server.shutil, "which", lambda _: None)
    d = Path(tempfile.mkdtemp())
    cert, key = server.generate_certificate(d, ["homelab.lan"], [HOST])
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(cert, key)
    if shutil.which("openssl"):
        assert "DNS:homelab.lan" in _cert_text(cert)


@needs_loopback
def test_port_checks():
    from app import server
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        with pytest.raises(server.ServerError, match="already in use"):
            server.check_port("127.0.0.1", s.getsockname()[1])
    with pytest.raises(server.ServerError, match="isn't an address of this machine"):
        server.check_port("203.0.113.77", 0)


def test_cli_refuses_server_mode_without_password(monkeypatch, capsys):
    monkeypatch.setenv("PFI_DATA_DIR", tempfile.mkdtemp())
    import importlib
    from app import __main__ as cli, db
    importlib.reload(db)
    assert cli.main(["--host", HOST, "--port", "8443"]) == 2
    assert "password" in capsys.readouterr().err
    assert cli.main(["--host", "not-an-ip"]) == 2


@needs_loopback
@pytest.mark.skipif(not shutil.which("openssl"), reason="openssl not installed")
def test_https_server_end_to_end():
    """Start the real server on loopback over HTTPS (server mode forced) and sign in through TLS."""
    import http.client
    import json
    import sys
    import time
    data = tempfile.mkdtemp()
    env = {**os.environ, "PFI_DATA_DIR": data, "PFI_NO_BROWSER": "1"}
    env.pop("PFI_DB", None)
    root = Path(__file__).resolve().parent.parent
    subprocess.run([sys.executable, "-c", f"from app import auth; auth.set_password({PASSWORD!r})"],
                   cwd=root, env=env, check=True)
    with socket.socket() as s:
        s.bind(("127.0.0.2", 0)) if sys.platform.startswith("linux") else s.bind(("127.0.0.1", 0))
        host, port = s.getsockname()
    if host == "127.0.0.1":
        pytest.skip("needs a second loopback address (Linux)")
    p = subprocess.Popen([sys.executable, "-m", "app", "--host", host, "--port", str(port), "--allow", "127.0.0.0/8"],
                         cwd=root, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        out = ""
        while "fingerprint" not in out and p.poll() is None:
            out += p.stdout.readline()
        assert "https://" in out, out
        ctx = ssl.create_default_context()
        ctx.load_verify_locations(Path(data) / "tls" / "cert.pem")     # trust exactly this certificate
        # check_hostname stays on: the certificate must name the address we connect to, as browsers require
        for _ in range(50):
            try:
                conn = http.client.HTTPSConnection(host, port, context=ctx, timeout=5)
                conn.request("GET", "/login")
                r = conn.getresponse()
                break
            except (ConnectionRefusedError, ssl.SSLError, OSError):
                time.sleep(0.2)
        assert r.status == 200 and b"Password" in r.read()
        conn.request("GET", "/")
        r = conn.getresponse(); r.read()
        assert r.status == 303
        conn.close()
    finally:
        p.terminate()
        try:
            p.wait(timeout=15)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()
