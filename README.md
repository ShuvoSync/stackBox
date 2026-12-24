# StackBox

StackBox is a simple local workspace for running small container apps from a browser dashboard.

No container commands are needed to use the dashboard. Use one launcher to start StackBox.

## Start in 3 steps

### 1. Install a container engine

Install a container engine that provides a Docker-compatible API socket and Compose support. The launcher detects an available engine automatically. If you have more than one installed, select one with `CONTAINER_ENGINE` when starting the launcher.

### 2. Start StackBox

Open a terminal in this folder and run the launcher with Bash:

```bash
bash start-stackbox.sh
```

The launcher detects the engine and socket, then:

- enables the engine socket when needed
- builds the shared module image
- starts the dashboard and Nginx proxy
- opens <http://localhost:8080>

You can also copy `stackBox.desktop` to your desktop or application menu and double-click it.

### 3. Use the dashboard

1. Open <http://localhost:8080>.
2. Use the filters to browse all, available, installed, or running apps.
3. Click **Install** on an available app.
4. Use **Start** or **Stop** to change its state.
5. Click **Open app** when it is running.

Example apps:

- <http://localhost:8080/quick-notes/>
- <http://localhost:8080/json-formatter/>
- <http://localhost:8080/expense-tracker/>
- <http://localhost:8080/url-shortener/>

These example apps are available in the dashboard but are not running by default. Install only the apps you want. Stop an app to keep it installed without running it; start it again at any time, or remove it to uninstall it.

The URL Shortener creates links on this machine; StackBox must be running for those links to redirect. For local destinations, include the port, such as `http://localhost:8080/quick-notes/`. Short-link mappings are stored in a persistent volume and survive app restarts and reinstalls.

## Stop StackBox

Double-click or run:

```bash
bash stop-stackbox.sh
```

This stops the core containers but keeps saved notes and module state.

## If something does not start

### Port 8080 is occupied

Change `"8080:80"` in `compose.yaml` to another host port, for example `"9090:80"`.

Start again:

```bash
bash start-stackbox.sh
```

Open the new URL, such as <http://localhost:9090>.

### The container engine is unavailable

Make sure your container engine is running and its API socket is available. If it uses a non-default socket path, set `CONTAINER_SOCKET` before starting:

```bash
CONTAINER_SOCKET=/path/to/engine.sock bash start-stackbox.sh
```

### The dashboard opens but a module fails

Check the engine's container list and logs, then use **Start** or **Uninstall** on the app card as appropriate.

## What the UI controls

In the browser dashboard you can:

- browse available and installed apps
- install apps
- start and stop apps independently
- view module health, which refreshes automatically while an app starts
- open modules
- remove apps
- update Nginx routes automatically

No terminal commands are required after `start-stackbox.sh` has started StackBox.

## How it works

```text
Browser
  |
  v
Nginx at http://localhost:8080
  |-- /                 -> StackBox dashboard
  `-- /module-name/     -> module container

StackBox controller
  |-- validates manifests
  |-- builds module images
  |-- starts and stops app containers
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

Refresh the dashboard and click **Install**.

## Persistent data

- `controller/state/installed_modules.json`: installed app metadata
- `proxy/routes.conf`: Nginx route configuration
- `stackbox-url-shortener-data`: persistent short-link mappings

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

`make clean` removes app images, saved app state, and temporary files.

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

For now, run StackBox only on a trusted local machine.
