# stackBox

stackBox is a simple local workspace for running small container apps from a browser dashboard.

No Docker commands are needed to use the dashboard. You only use one launcher once to start stackBox.

## Start in 3 steps

### 1. Install Podman

On Fedora/RHEL:

```bash
sudo dnf install podman podman-compose
```

On Ubuntu/Debian:

```bash
sudo apt update
sudo apt install podman podman-compose
```

Check that it installed:

```bash
podman --version
podman-compose --version
```

### 2. Start stackBox

Open a terminal in this folder and run:

```bash
chmod +x start-stackbox.sh stop-stackbox.sh
./start-stackbox.sh
```

The launcher:

- enables the Podman service
- builds the shared module image
- starts the dashboard and Nginx proxy
- opens <http://localhost:8080>

You can also copy `stackBox.desktop` to your desktop or application menu and double-click it.

### 3. Use the dashboard

1. Open <http://localhost:8080>.
2. Add a command or note to the **Snippet and Command Vault**.
3. Click **Add Module** below an example app.
4. Wait until the card says **Healthy**.
5. Click **Open App**.

Example apps:

- <http://localhost:8080/quick-notes/>
- <http://localhost:8080/json-formatter/>
- <http://localhost:8080/expense-tracker/>
- <http://localhost:8080/url-shortener/>

These example apps are available in the dashboard but are not running by default. Add only the apps you want, and remove them again at any time.

## Stop stackBox

Double-click or run:

```bash
./stop-stackbox.sh
```

This stops the core containers but keeps saved notes and module state.

## If something does not start

### Port 8080 is occupied

Change `"8080:80"` in `compose.yaml` to another host port, for example `"9090:80"`.

Start again:

```bash
./start-stackbox.sh
```

Open the new URL, such as <http://localhost:9090>.

### Podman is not allowed

Make sure Podman works for your current user:

```bash
systemctl --user enable --now podman.socket
podman ps
```

Do not run the app as root. The launcher uses a rootless Podman socket.

### The dashboard opens but a module fails

Open the dashboard and use **Remove** if the module is partially installed, then add it again.

Useful Podman checks:

```bash
podman ps
podman logs stackbox-controller
podman logs stackbox-edge-proxy
```

## What the UI controls

In the browser dashboard you can:

- save and copy snippets
- add modules
- view module health
- open modules
- remove modules
- update Nginx routes automatically

No terminal commands are required after `start-stackbox.sh` has started stackBox.

## How it works

```text
Browser
  |
  v
Nginx at http://localhost:8080
  |-- /                 -> stackBox dashboard
  `-- /module-name/     -> module container

stackBox controller
  |-- validates manifests
  |-- builds module images
  |-- starts module containers
  |-- checks health
  `-- updates Nginx routes
```

The core containers use this network:

```text
stackbox-net
  |-- stackbox-controller
  |-- stackbox-edge-proxy
  `-- active module containers
```

## Add a module

Create `modules/<module-name>/` with:

- `manifest.yaml`
- `Containerfile`
- `service.py`

Example manifest:

```yaml
name: uuid-gen
port: 8004
health_path: /health
```

Rules:

- the folder name must exactly match `name`
- use lowercase letters, numbers, and hyphens
- port must be from `1024` to `65535`
- health path must start with `/`

Example Containerfile:

```dockerfile
FROM localhost/stackbox-module-base:latest
WORKDIR /app
COPY service.py .
CMD ["uvicorn", "service:app", "--host", "0.0.0.0", "--port", "8004"]
```

Refresh the dashboard and click **Add Module**.

## Persistent data

- `controller/state/vault.json`: saved notes and commands
- `controller/state/installed_modules.json`: active module metadata
- `proxy/routes.conf`: Nginx route configuration

## Advanced Make commands

The launcher is recommended. These commands are also available:

```bash
make help
make up
make down
make restart
make logs
make clean
```

`make clean` removes modules, images, saved state, and temporary files.

## Good for

- learning container workflows
- testing small FastAPI apps
- local demos
- developing a browser-based module dashboard

## Not ready for

- public hosting
- production authentication
- multi-user access
- secrets management
- high-security workloads

For now, run stackBox only on a trusted local machine.
