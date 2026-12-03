"""Start the app:  python -m app [--host ADDRESS] [--port N] [--name NAME] [--allow NETWORK]
Set the server-mode password:  python -m app password

Without --host it runs in local mode on 127.0.0.1 (only this computer). With --host set to a network
address (or 0.0.0.0) it runs in server mode: HTTPS with a new self-signed certificate at every start,
sign-in required, private networks only. See docs/server.md."""
import argparse
import getpass
import os
import sys
import webbrowser
from threading import Timer

import uvicorn


def set_password() -> int:
    from . import auth
    print("Set the password for signing in to this server (at least %d characters)." % auth.MIN_LENGTH)
    while True:
        pw = getpass.getpass("New password: ")
        if pw != getpass.getpass("Repeat it: "):
            print("They don't match; try again.")
            continue
        try:
            auth.set_password(pw)
        except ValueError as e:
            print(e)
            continue
        print("Password saved (only a scrypt hash is stored, in data/server.db). Every device has been signed out.")
        return 0


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="python -m app", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", nargs="?", choices=["password"], help="'password' sets the server-mode password")
    ap.add_argument("--host", help="address to listen on: 127.0.0.1 (default, this computer only), "
                                   "this machine's LAN address, or 0.0.0.0 for all")
    ap.add_argument("--port", type=int, help="default 8765 locally, 443 in server mode")
    ap.add_argument("--name", action="append", default=None,
                    help="extra name for this server (e.g. homelab.lan); repeat for more")
    ap.add_argument("--allow", action="append", default=None,
                    help="network allowed to connect (e.g. 192.168.1.0/24); repeat for more. "
                         "Default: private networks only")
    a = ap.parse_args(argv)
    if a.command == "password":
        return set_password()

    from . import server
    try:
        cfg = server.load(a.host, a.port, a.name, a.allow)
    except server.ServerError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 2
    # app.main reads its settings from the environment when it's imported (below, by uvicorn).
    os.environ["PFI_HOST"], os.environ["PFI_PORT"] = cfg.host, str(cfg.port)
    if cfg.names:
        os.environ["PFI_SERVER_NAMES"] = ",".join(cfg.names)
    if a.allow:
        os.environ["PFI_ALLOW_FROM"] = ",".join(a.allow)

    if not cfg.server_mode:
        url = cfg.url()
        if (os.environ.get("PFI_NO_BROWSER") or os.environ.get("TALLY_NO_BROWSER")) != "1":
            Timer(1.5, lambda: webbrowser.open(url)).start()
        print(f"Personal Finance Insights is running at {url}  (only this computer can reach it). Press Ctrl+C to stop.")
        # 127.0.0.1 = loopback only. Nothing on your network can connect.
        uvicorn.run("app.main:app", host="127.0.0.1", port=cfg.port, log_level="warning")
        return 0

    # ---- server mode
    from . import auth, db
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        print("Warning: running as root is not recommended. See docs/server.md for running on port 443 as a "
              "normal user.", file=sys.stderr)
    if not auth.password_set():
        print("Server mode needs a sign-in password first. Run:  sh run.sh password   (Windows: run.bat password)",
              file=sys.stderr)
        return 2
    try:
        server.check_port(cfg.host, cfg.port)
        if cfg.cert:
            cert, key = cfg.cert, cfg.key
            origin = "your certificate"
        else:
            cert, key = server.generate_certificate(db.DATA_DIR / "tls", cfg.hostnames(), cfg.addresses())
            origin = "a new self-signed certificate (made just now)"
        fp = server.fingerprint(cert)
    except server.ServerError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 2
    names = ", ".join(cfg.hostnames() + cfg.addresses())
    print("Personal Finance Insights — server mode\n"
          f"  Open:        {cfg.url()}\n"
          f"  Listening:   {cfg.host}:{cfg.port} (HTTPS, {origin})\n"
          f"  Names:       {names}\n"
          f"  Allowed:     {', '.join(str(n) for n in cfg.allow_from)}\n"
          f"  Certificate SHA-256 fingerprint (compare with your browser's certificate details):\n"
          f"    {fp}\n"
          "  Press Ctrl+C to stop.", flush=True)
    uvicorn.run("app.main:app", host=cfg.host, port=cfg.port, log_level="warning",
                ssl_certfile=str(cert), ssl_keyfile=str(key), proxy_headers=False, server_header=False,
                date_header=False)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
