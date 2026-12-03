# Running it on a home server

By default the app runs in **local mode**: it listens on `127.0.0.1`, so only the computer it runs on can use it. **Server mode** runs it on a machine in your home lab (a mini PC, NAS or Raspberry Pi) so your phones, tablets and laptops can use it over your home network, or over Tailscale when you're away.

**Contents:** [What server mode does](#what-server-mode-does) · [Quick start](#quick-start) · [Set-up on a Linux server](#set-up-on-a-linux-server) · [Run it as a service on port 443](#run-it-as-a-service-on-port-443) · [Connecting from your devices](#connecting-from-your-devices) · [The certificate warning](#the-certificate-warning) · [Using your own certificate](#using-your-own-certificate) · [Settings](#settings) · [Backups and updates](#backups-and-updates) · [Away from home](#away-from-home) · [What protects your data](#what-protects-your-data) · [Troubleshooting](#troubleshooting)

## What server mode does

Server mode starts when you give the app a network address with `--host` (anything other than `127.0.0.1`).

```mermaid
flowchart LR
    subgraph LAN["Your home network / Tailscale"]
        P["Phone"] & T["Tablet"] & L["Laptop"]
    end
    subgraph S["Home server"]
        A["Personal Finance Insights<br/>https://192.168.1.50 (port 443)"]
        D[("data/<br/>finance.db, server.db, tls/")]
    end
    P & T & L -- "HTTPS + sign-in" --> A --> D
    I(("Internet")) -. "no port forwarding:<br/>can't reach it" .-x A
```

| | Local mode (default) | Server mode |
|---|---|---|
| Listens on | `127.0.0.1:8765` | the address you choose, port **443** by default |
| Encryption | none needed (never leaves the computer) | **HTTPS** with a **new self-signed certificate made at every start** (or your own) |
| Sign-in | none | **password**, set on the server; per-device sessions you can sign out |
| Who can connect | only this computer | only **private networks** (home LAN, Tailscale, VPN), configurable |
| Wrong address in the browser's Host header | refused | refused |

Everything else is identical: same pages, same data folder, still no outside network access by the app itself.

## Quick start

On the server, in the app folder (see [Install and run](install.md) to get it there):

```sh
sh run.sh password                                   # once: choose the sign-in password (≥10 characters)
hostname -I                                          # find the server's address, e.g. 192.168.1.50
sh run.sh --host 192.168.1.50 --port 8443            # try it on a high port first
```

It prints something like:

```
Personal Finance Insights — server mode
  Open:        https://192.168.1.50:8443
  Listening:   192.168.1.50:8443 (HTTPS, a new self-signed certificate (made just now))
  Names:       homelab, homelab.local, 192.168.1.50
  Allowed:     127.0.0.0/8, 10.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16, 100.64.0.0/10, ...
  Certificate SHA-256 fingerprint (compare with your browser's certificate details):
    09:90:71:0A:EA:71:E3:F8:...:F4:C0:55
```

Open that address on your phone, accept the certificate (see [below](#the-certificate-warning)), and sign in. For port 443 and starting automatically, set it up as a [service](#run-it-as-a-service-on-port-443).

<img src="screenshots/server-login.png" alt="Sign-in page in server mode" width="640">

## Set-up on a Linux server

Tested on Debian/Ubuntu; other distributions are the same with their package manager.

1. **Give the server a fixed address.** Reserve its IP in your router's DHCP settings (or set a static IP). The certificate and the allowed Host names include that address.
2. **Install the basics** (OpenSSL makes the certificate):
   ```sh
   sudo apt install python3 python3-venv openssl git
   ```
3. **Create a user for the app** (don't run it as root) and get the code:
   ```sh
   sudo useradd --system --create-home --home-dir /opt/personalfinanceinsights --shell /usr/sbin/nologin pfi
   sudo -u pfi git clone https://github.com/prasadchawak/PersonalFinanceInsights.git /opt/personalfinanceinsights/app
   cd /opt/personalfinanceinsights/app
   ```
4. **Bring your data** (optional). To move from your computer: stop the app there and copy its whole `data` folder to `/opt/personalfinanceinsights/app/data`, then `sudo chown -R pfi:pfi /opt/personalfinanceinsights/app/data`.
5. **Set the password** (this also creates the app's Python environment the first time):
   ```sh
   sudo -u pfi sh run.sh password
   ```
6. **Try it** on a high port: `sudo -u pfi sh run.sh --host 192.168.1.50 --port 8443`, open `https://192.168.1.50:8443` on another device, then press Ctrl+C.

## Run it as a service on port 443

Ports below 1024 need a privilege on Linux. Don't run the app as root; let systemd give it just that one capability. Create `/etc/systemd/system/pfi.service`:

```ini
[Unit]
Description=Personal Finance Insights
After=network-online.target
Wants=network-online.target

[Service]
User=pfi
Group=pfi
WorkingDirectory=/opt/personalfinanceinsights/app
ExecStart=/opt/personalfinanceinsights/app/.venv/bin/python -m app --host 192.168.1.50 --port 443 --name homelab.lan
Environment=PFI_NO_BROWSER=1
Restart=on-failure
# Only the right to use port 443; nothing else
AmbientCapabilities=CAP_NET_BIND_SERVICE
CapabilityBoundingSet=CAP_NET_BIND_SERVICE
NoNewPrivileges=true
# The app can write only its data folder
ProtectSystem=strict
ProtectHome=true
ReadWritePaths=/opt/personalfinanceinsights/app/data
PrivateTmp=true

[Install]
WantedBy=multi-user.target
```

Then:

```sh
sudo systemctl daemon-reload
sudo systemctl enable --now pfi
journalctl -u pfi -n 20          # shows the address and today's certificate fingerprint
```

Change `192.168.1.50` to your server's address. `--name homelab.lan` is optional: add it (repeat `--name` for more) if you reach the server by a name from your router's DNS or `/etc/hosts`; it goes into the certificate and the allowed Host names. The machine's own hostname and `hostname.local` are added automatically.

**Without systemd** you can instead allow the app's Python to use low ports once (repeat after Python is upgraded):
`sudo setcap 'cap_net_bind_service=+ep' "$(readlink -f .venv/bin/python)"`.

**Firewall** (recommended): allow 443 only from your network, e.g. with ufw:
`sudo ufw allow from 192.168.1.0/24 to any port 443 proto tcp`. **Never forward port 443 on your router to this server.**

**Other systems:** server mode works the same on Windows (`run.bat --host 192.168.1.50 --port 443`) and macOS (`sh run.sh --host …`); both let ordinary users use port 443. You'd need to keep it running yourself (Task Scheduler / launchd).

## Connecting from your devices

1. Open `https://192.168.1.50` (or `https://homelab.lan`) in the browser. Plain `http://` doesn't work: server mode is HTTPS only.
2. The browser warns that the certificate isn't trusted. Check the fingerprint (next section), then continue.
3. Sign in. Each device stays signed in for 14 days after it was last used (90 days at most).
4. On a phone, use **Add to Home Screen** for an app-like icon.

**🔒** at the top right opens **Signed-in devices**: every browser that's signed in, when it was last used, and buttons to sign one out, sign out all others, or sign out of this device.

<img src="screenshots/server-devices.png" alt="Signed-in devices page with sign-out buttons" width="900">

## The certificate warning

The app makes a **new self-signed certificate every time it starts**, so no certificate or key lingers on disk between runs. No public certificate authority vouches for it, so browsers show a warning the first time, and again after each restart because the certificate has changed.

**Check that it's really your server** before continuing: open the certificate details from the warning page (Chrome/Edge: *Not secure → Certificate details*; Firefox: *Advanced → View Certificate*; Safari: *Show Certificate*) and compare the **SHA-256 fingerprint** with the one the server printed at start-up (`journalctl -u pfi -n 20`). If they match, continue. If they don't, something else is answering on that address: don't sign in.

The certificate is valid for the server's address(es), its hostname, `hostname.local`, any `--name`, and `localhost`; it uses an ECDSA P-256 key and is valid for 397 days (it's replaced at every start anyway). The key is readable only by the app's user (`data/tls/key.pem`, mode 600).

Browsers only remember an exception for one certificate. If clicking through after every restart gets tedious, use your own certificate.

## Using your own certificate

Give the app a certificate and key (PEM files) and it uses them instead of making one:

```ini
Environment=PFI_TLS_CERT=/opt/personalfinanceinsights/tls/cert.pem
Environment=PFI_TLS_KEY=/opt/personalfinanceinsights/tls/key.pem
```

Two good ways to get one your devices trust without warnings:
- **Your own small certificate authority**, e.g. with `mkcert`: create a certificate for `homelab.lan` and `192.168.1.50`, and install mkcert's root certificate on each of your devices once.
- **Tailscale HTTPS:** `tailscale cert` issues a publicly trusted certificate for the server's `*.ts.net` name. Use that name with `--name` and connect through Tailscale.

The key file must be readable by the `pfi` user and nobody else.

## Settings

Every setting can be a command-line option or an environment variable (for the systemd file).

| Option | Environment variable | Default | Meaning |
|---|---|---|---|
| `--host` | `PFI_HOST` | `127.0.0.1` (local mode) | Address to listen on: the server's LAN address, or `0.0.0.0` for all of its addresses. Must be an IP address, not a name. |
| `--port` | `PFI_PORT` | `8765` local, `443` server | Port |
| `--name` (repeatable) | `PFI_SERVER_NAMES` (comma-separated) | hostname, hostname.local | Extra names for the certificate and the allowed Host names |
| `--allow` (repeatable) | `PFI_ALLOW_FROM` (comma-separated) | private ranges (below) | Networks allowed to connect; everything else gets 403 |
| | `PFI_TLS_CERT`, `PFI_TLS_KEY` | made at every start | Your own certificate and key |
| | `PFI_DATA_DIR` | `data` in the app folder | Data folder (databases, `server.db`, `tls/`, backups) |

Default allowed networks: `127.0.0.0/8`, `10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16` (home networks), `100.64.0.0/10` (Tailscale), `169.254.0.0/16`, `::1`, `fc00::/7`, `fe80::/10`. To allow only your own subnet: `--allow 192.168.1.0/24` (add `--allow 100.64.0.0/10` to keep Tailscale).

**Password:** `sh run.sh password` on the server sets or changes it and signs out every device. Only a scrypt hash is stored, in `data/server.db` (with the sessions). Forgot it? Run the command again.

## Backups and updates

- **Backups:** `sudo -u pfi sh backup.sh` writes a snapshot of every organisation to `data/backups/`. A daily timer or cron job is a good idea, plus copying the backups off the server. Backups don't include `server.db` (password and sessions); after restoring on a new server, set the password again.
- **Updates:** back up, then `sudo -u pfi git pull` in the app folder and `sudo systemctl restart pfi`. Databases are upgraded automatically on start.
- **Logs:** `journalctl -u pfi`. The app logs only warnings and errors, never your data.

## Away from home

Use **Tailscale** (or another VPN) on the server and your phone, and connect to the server's Tailscale address or name. Tailscale's range is allowed by default. **Don't open a port on your router:** the app is designed for trusted private networks, not the open internet.

## What protects your data

| Layer | Protects against |
|---|---|
| Allowed networks (403 for anything else) | Connections from outside your home network/VPN, even if a port is forwarded by mistake |
| HTTPS | Others on the Wi-Fi reading or changing what your browser sends and receives |
| Fingerprint check on first visit | A device on your network pretending to be the server |
| Password + rate limit (5 tries per 15 minutes per address) | Other people on your network using the app |
| Sessions in HttpOnly, Secure, SameSite cookies; sign-out per device | Stolen or lost devices (sign them out), scripts in pages reading the cookie |
| Host-name check and cross-site request checks | Malicious websites in your own browser reaching the app (DNS rebinding, CSRF) |
| Strict Content-Security-Policy, no outside resources | Pages loading or sending anything elsewhere |
| Running as a normal user with one capability | A bug in the app taking over the server |
| Full-disk encryption on the server (LUKS) | Someone taking the server or its disk |

It does **not** protect against someone who knows your password and is on your network, malware on one of your own devices, or someone with root on the server.

## Troubleshooting

| Problem | Fix |
|---|---|
| "Not allowed to use port 443" | Use the systemd service above, or `setcap`, or a port above 1024 (`--port 8443`). Don't run as root. |
| "… isn't an address of this machine" | `--host` must be one of the server's own addresses (`hostname -I`), or `0.0.0.0`. |
| "Server mode needs a sign-in password first" | `sh run.sh password` (as the same user the app runs as). |
| "Couldn't create a certificate" | Install OpenSSL (`sudo apt install openssl`), or supply your own certificate. |
| Browser: "Forbidden: this address isn't allowed to connect" | The device isn't on an allowed network. Check `--allow`, or connect through your VPN. |
| Browser: "Forbidden host" | You used a name the server doesn't know. Add it with `--name`. |
| Browser can't connect at all | Check the server is running (`systemctl status pfi`), the address and port, and the firewall. Use `https://`, not `http://`. |
| Warning after every restart | Expected with the generated certificate; see [Using your own certificate](#using-your-own-certificate). |
| "Too many attempts" | Wait 15 minutes, or sign in from another device. |
| Signed out unexpectedly | 14 days without use, the password was changed, or someone used *Sign out all other devices*. |
