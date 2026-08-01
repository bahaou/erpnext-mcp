# erpnext-mcp — Setup Guide

**By Weslati Baha**
📺 YouTube: [Weslati Baha](https://www.youtube.com/@weslatibaha4762)

This guide goes with my video on connecting Claude to ERPNext using MCP
(Model Context Protocol). It covers the full setup — from the Python
environment to running the MCP server as a systemd service, plus exposing
it publicly with Nginx/SSL or ngrok.

If this helped you, consider subscribing to the channel for more ERPNext
and AI-automation content.

---

An MCP (Model Context Protocol) server that exposes ERPNext data (companies,
item groups, warehouses, stock balance, sales analytics) as tools, running as
a systemd service on this VM.

## Location

```
/opt/erpnext-mcp/
├── erpnext_mcp.py       # the MCP server script
├── .env                 # ERPNext URL + API credentials + port config
├── erpnext-mcp.service  # systemd unit file (copy of the one in /etc/systemd/system)
├── venv/                # Python virtual environment (packages installed here)
└── __pycache__/
```

The live systemd unit file is at `/etc/systemd/system/erpnext-mcp.service`.
The copy inside `/opt/erpnext-mcp/` is just a reference — always edit
`/etc/systemd/system/erpnext-mcp.service` directly, then copy it back:

```bash
sudo cp /etc/systemd/system/erpnext-mcp.service /opt/erpnext-mcp/erpnext-mcp.service
```

## Configuration (`.env`)

```
ERPNEXT_URL=http://localhost:8007
ERPNEXT_API_KEY=your_key
ERPNEXT_API_SECRET=your_secret

MCP_PORT=8010
ALLOWED_HOSTS=*
MCP_LOG_LEVEL=INFO
```

- `ERPNEXT_URL` — base URL of the ERPNext site the server talks to.
- `ERPNEXT_API_KEY` / `ERPNEXT_API_SECRET` — ERPNext API credentials (from
  User > API Access in ERPNext).
- `MCP_PORT` — port the MCP server listens on (default 8010).
- `ALLOWED_HOSTS` — comma-separated allow-list for the Host header (DNS
  rebinding protection). Use `*` for local/demo use, or set to your specific
  domain (e.g. an ngrok hostname) once you have one.
- `MCP_LOG_LEVEL` — log verbosity.

## One-time setup

**1. Create the venv and install packages**

```bash
cd /opt/erpnext-mcp
python3 -m venv venv
source venv/bin/activate
pip install --upgrade pip
pip install requests python-dotenv "mcp[cli]<2"
```

> Note the `<2` pin — the `mcp` SDK released a breaking v2.0.0 that
> restructured `mcp.server.fastmcp`. This script uses the v1-style API, so
> installing plain `mcp[cli]` (no pin) will grab v2 and break the import.

**2. Copy the unit file into systemd and register it**

The `.service` file living in the project folder is just a local copy —
systemd only reads unit files from `/etc/systemd/system/`. It has to be
copied there once before any `systemctl` command will recognize the service:

```bash
sudo cp /opt/erpnext-mcp/erpnext-mcp.service /etc/systemd/system/erpnext-mcp.service
sudo systemctl daemon-reload
sudo systemctl enable erpnext-mcp.service
sudo systemctl start erpnext-mcp.service
```

- `daemon-reload` tells systemd to re-scan `/etc/systemd/system/` and pick
  up the new/changed unit file — required every time that file is added or
  edited, or `systemctl` will silently keep using the old version.
- `enable` makes it start automatically on boot.
- `start` starts it right now.

## Running as a service

Start / stop / restart:

```bash
sudo systemctl start erpnext-mcp.service
sudo systemctl stop erpnext-mcp.service
sudo systemctl restart erpnext-mcp.service
```

Check status:

```bash
sudo systemctl status erpnext-mcp.service
```

Enable/disable auto-start on boot:

```bash
sudo systemctl enable erpnext-mcp.service
sudo systemctl disable erpnext-mcp.service
```

Tail live logs:

```bash
sudo journalctl -u erpnext-mcp.service -f
```

After editing `erpnext_mcp.py` or `.env`, restart the service to pick up
changes:

```bash
sudo systemctl restart erpnext-mcp.service
```

After editing the `.service` unit file itself, reload systemd first:

```bash
sudo systemctl daemon-reload
sudo systemctl restart erpnext-mcp.service
```
	
## Running manually (for debugging, without systemd)

```bash
cd /opt/erpnext-mcp
source venv/bin/activate
python erpnext_mcp.py
```

Expected output:

```
Starting MCP server on port 8010, targeting ERPNext at http://localhost:8007
```

Ctrl+C to stop.

## Adding a new package

Any time the script needs a new library:

```bash
cd /opt/erpnext-mcp
source venv/bin/activate
pip install <package-name>
sudo systemctl restart erpnext-mcp.service
```

## Exposing the MCP server publicly

The service only listens on `0.0.0.0:8010` locally by default. To use it
from an external MCP client (e.g. Claude, or any remote tool), pick **one**
of the two options below.

### Option A — Nginx reverse proxy + SSL (recommended for a permanent setup)

Use this if you have a domain name pointing at this VM's public IP.

**1. Install Nginx and Certbot**

```bash
sudo apt update
sudo apt install nginx certbot python3-certbot-nginx -y
```

**2. Create an Nginx site config**

```bash
sudo nano /etc/nginx/sites-available/erpnext-mcp
```

```nginx
server {
    listen 80;
    server_name mcp.yourdomain.com;

    location / {
        proxy_pass http://127.0.0.1:8010;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;

        # required for streamable-http / long-lived MCP connections
        proxy_buffering off;
        proxy_read_timeout 3600s;
        proxy_send_timeout 3600s;
    }
}
```

Replace `mcp.yourdomain.com` with your actual domain (must already point to
this server's IP via an A record).

**3. Enable the site and reload Nginx**

```bash
sudo ln -s /etc/nginx/sites-available/erpnext-mcp /etc/nginx/sites-enabled/
sudo nginx -t
sudo systemctl reload nginx
```

**4. Get a free SSL certificate (Let's Encrypt)**

```bash
sudo certbot --nginx -d mcp.yourdomain.com
```

Certbot will edit the Nginx config automatically to add the SSL block and
redirect HTTP → HTTPS. It also sets up auto-renewal; you can verify with:

```bash
sudo certbot renew --dry-run
```

**5. Update `.env` to allow this host**

```
ALLOWED_HOSTS=mcp.yourdomain.com
```

```bash
sudo systemctl restart erpnext-mcp.service
```

Your MCP server is now reachable at `https://mcp.yourdomain.com`.

**6. Open the firewall (if using ufw)**

```bash
sudo ufw allow 'Nginx Full'
```

### Option B — ngrok (quick/temporary, no domain needed)

Good for testing or short-lived demos.

**1. Install ngrok**

```bash
curl -sSL https://ngrok-agent.s3.amazonaws.com/ngrok.asc \
  | sudo tee /etc/apt/trusted.gpg.d/ngrok.asc >/dev/null
echo "deb https://ngrok-agent.s3.amazonaws.com buster main" \
  | sudo tee /etc/apt/sources.list.d/ngrok.list
sudo apt update
sudo apt install ngrok -y
```

**2. Authenticate (one-time, needs your ngrok account token)**

```bash
ngrok config add-authtoken <your-authtoken>
```

**3. Start the tunnel**

```bash
ngrok http 8010
```

This prints a public URL like `https://abc123.ngrok-free.app` — that's your
live MCP endpoint. Keep this terminal session running (or run it under
`screen`/`tmux`/its own systemd service, see below).

**4. Update `.env` to allow the ngrok host**

```
ALLOWED_HOSTS=abc123.ngrok-free.app
```

```bash
sudo systemctl restart erpnext-mcp.service
```

> Note: the free ngrok tier gives you a new random URL every time you
> restart the tunnel, so you'll need to update `ALLOWED_HOSTS` again after
> each restart — or use `ALLOWED_HOSTS=*` for convenience during testing
> (less secure, fine for short demos).

**5. (Optional) Run ngrok as its own systemd service so it survives reboots**

```bash
sudo nano /etc/systemd/system/ngrok-mcp.service
```

```ini
[Unit]
Description=ngrok tunnel for erpnext-mcp
After=network.target erpnext-mcp.service

[Service]
Type=simple
ExecStart=/usr/local/bin/ngrok http 8010 --log=stdout
Restart=on-failure
RestartSec=5
User=root

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable ngrok-mcp.service
sudo systemctl start ngrok-mcp.service
```

Get the current public URL any time with:

```bash
curl -s http://127.0.0.1:4040/api/tunnels | grep public_url
```

## Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| `status=203/EXEC` | `ExecStart` path in the `.service` file doesn't match the real folder/venv path | Fix `WorkingDirectory` / `ExecStart` to match `pwd` and `ls` exactly |
| `status=2/INVALIDARGUMENT` or file-not-found style errors | Script filename in `ExecStart` doesn't match the actual `.py` filename | `ls -la /opt/erpnext-mcp` and correct the filename in the service file |
| `Assignment outside of section. Ignoring.` | Unit file is missing the `[Unit]` header on line 1 | Add `[Unit]` as the very first line |
| `status=1/FAILURE` with no clear reason from `systemctl status` | Generic Python exception — need the real traceback | Run manually: `/opt/erpnext-mcp/venv/bin/python /opt/erpnext-mcp/erpnext_mcp.py` |
| `ModuleNotFoundError: No module named 'requests'` (or similar) | Package not installed in *this* venv | `source venv/bin/activate && pip install requests python-dotenv "mcp[cli]"` |
| `Invalid Host header` | `ALLOWED_HOSTS` in `.env` doesn't include the domain/host you're connecting from | Add that host to `ALLOWED_HOSTS`, or set to `*` temporarily |
| `ModuleNotFoundError: No module named 'mcp.server.fastmcp'` even though `pip show mcp` finds it | `pip install "mcp[cli]"` grabbed the new v2.0.0 SDK, which restructured this module | `pip uninstall mcp -y && pip install "mcp[cli]<2"` |
| `bash: .../venv/bin/pip: bad interpreter: No such file or directory` | The venv's parent folder got renamed/moved after the venv was created (shebang paths break) | Delete and recreate the venv from its current location: `rm -rf venv && python3 -m venv venv` |
| `Permission denied` during `pip install` inside an active venv | The venv folder is owned by `root` (often from an earlier `sudo python3 -m venv` or `sudo pip install`) | `sudo chown -R $USER:$USER /opt/erpnext-mcp` then reinstall without `sudo` |
| `systemctl status` says unit not found / changes don't take effect | `.service` file was only edited/created in the project folder, never copied to `/etc/systemd/system/`, or `daemon-reload` wasn't run after editing | `sudo cp erpnext-mcp.service /etc/systemd/system/ && sudo systemctl daemon-reload` |

General rule: when systemd fails with a cryptic exit code, always reproduce
by running the exact `ExecStart` command manually in the terminal — it will
show the real Python error instead of just a status code.

---

## About

Written by **Weslati Baha** to accompany the YouTube video on using Claude +
MCP with ERPNext.

📺 Subscribe: [youtube.com/@weslatibaha4762](https://www.youtube.com/@weslatibaha4762)

Questions or issues? Drop a comment on the video.
