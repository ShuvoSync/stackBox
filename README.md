# stackBox

**A self-service, runtime-agnostic micro-app workspace and container orchestrator.**

`stackBox` launches an immediate developer control center equipped with a persistent **Snippet & Command Vault** alongside an automated container lifecycle controller. From a single dark-mode dashboard, you can validate, build, attach, health-check, and tear down isolated micro-apps on a shared bridge network—dynamically updating Nginx reverse-proxy routes without restarting the core service.

---

## Core Capabilities

- **Default Workspace Feature (Snippet & Command Vault):** Ready immediately upon startup to store, persist, and 1-click copy frequently used container commands, curl requests, and operational notes.
- **Manifest-Driven Module Validation (`manifest.yaml`):** Automatically discovers modules under `modules/` and validates their `name`, `port`, and `health_path` before permitting container builds or proxy routing.
- **Shared Base Image Optimization:** Pre-builds a lightweight Python runtime base (`localhost/stackbox-module-base:latest`) so individual micro-apps build in seconds by copying only their application entrypoint.
- **Non-Blocking Container Lifecycle Management:** Uses async execution (`FastAPI` + `asyncio.to_thread`) and atomic state persistence to build images, start isolated containers, probe `/health` endpoints concurrently, and purge containers/images cleanly upon removal.
- **Dynamic Reverse-Proxy Routing:** Rewrites and hot-reloads Nginx upstream routes (`/{module-name}/`) with HTTP/1.1 keepalive support and zero core downtime.
- **Runtime-Agnostic OCI Design:** Works seamlessly with **Podman**, **Docker**, or any OCI-compatible container engine via configurable socket mounting (`CONTAINER_SOCKET`).

---

## System Architecture

```text
                        ┌───────────────────────────────────────┐
                        │           Client Browser              │
                        │        http://localhost:8080          │
                        └───────────────────┬───────────────────┘
                                            │
                                            ▼
                        ┌───────────────────────────────────────┐
                        │      Nginx Edge Proxy (Port 80)       │
                        │   /              ──► Controller       │
                        │   /{module}/     ──► Dynamic Routes   │
                        └─────────┬─────────────────┬───────────┘
                                  │                 │
         ┌────────────────────────▼───┐         ┌───▼────────────────────────┐
         │     stackBox Controller    │         │   Isolated Module Containers │
         │  - FastAPI + Jinja2 UI     │         │  - quick-notes  (:8001)    │
         │  - Snippet & Command Vault │◄───────►│  - json-formatter (:8002)  │
         │  - Manifest Validator      │  Health │  - expense-tracker (:8003) │
         │  - Container Socket Client │  Probes └────────────────────────────┘
         └──────────────┬─────────────┘
                        │  Builds / Runs / Purges via Container Socket
                        ▼
         ┌────────────────────────────┐
         │   OCI Container Runtime    │
         │  (Podman / Docker / etc.)  │
         └────────────────────────────┘
```

---

## Project Structure

```text
stackBox/
├── compose.yaml                 # Multi-service orchestration & bridge network
├── proxy/
│   └── routes.conf              # Nginx gateway config with dynamic route markers
├── controller/
│   ├── Containerfile            # Controller image definition
│   ├── requirements.txt         # FastAPI, Jinja2, HTTPX, PyYAML
│   ├── server.py                # Async controller, manifest validator & proxy sync
│   ├── state/                   # Persisted JSON state (vault & active modules)
│   └── templates/
│       └── dashboard.html       # Dark-mode Tailwind CSS control center UI
└── modules/
    ├── base/
    │   ├── Containerfile        # Shared Python + FastAPI base layer
    │   └── requirements.txt
    ├── quick-notes/
    │   ├── Containerfile
    │   ├── manifest.yaml
    │   └── service.py
    ├── json-formatter/
    │   ├── Containerfile
    │   ├── manifest.yaml
    │   └── service.py
    └── expense-tracker/
        ├── Containerfile
        ├── manifest.yaml
        └── service.py
```

---

## Module Contract (`manifest.yaml`)

Every pluggable micro-app placed in `modules/<module-name>/` must include a `Containerfile` and a `manifest.yaml` file adhering to this schema:

```yaml
name: quick-notes      # Must match the folder slug ([a-z0-9-]+)
port: 8001             # Internal container port (1024 - 65535)
health_path: /health   # HTTP endpoint returning 200 OK for live telemetry
```

If a module is missing `manifest.yaml`, declares a mismatched `name`, uses an invalid port, or omits a leading `/` in `health_path`, `stackBox` blocks the build and surfaces a clear validation error banner in the dashboard.
## Quickstart

### 1. Clone the Repository

```bash
git clone [https://github.com/your-username/stackBox.git](https://github.com/your-username/stackBox.git)
cd stackBox
```

### 2. Build the Shared Module Base Image

Pre-build the shared Python runtime base once so adding modules skips dependency downloads:

```bash
# Using Podman
podman build -f modules/base/Containerfile -t localhost/stackbox-module-base:latest modules/base

# Or using Docker / any OCI builder
docker build -f modules/base/Containerfile -t localhost/stackbox-module-base:latest modules/base
```

### 3. Start stackBox

Point `CONTAINER_SOCKET` to your active container engine socket and launch the stack:

```bash
# With Podman (rootless)
systemctl --user enable --now podman.socket
CONTAINER_SOCKET=/run/user/$(id -u)/podman/podman.sock podman compose up -d --build

# Or with Docker / other OCI socket
CONTAINER_SOCKET=/var/run/docker.sock docker compose up -d --build
```

Open **`http://localhost:8080/`** in your browser.

---

## How the Container Lifecycle Works

1. **Startup:** `edge-proxy` (Nginx) and `controller` (FastAPI) boot on the isolated `stackbox-net` bridge network. The **Snippet & Command Vault** is immediately usable.
2. **Add Module:** Clicking **Add Module** validates `manifest.yaml`, builds `localhost/stackbox-<name>:latest` on top of the shared base image, launches the container on `stackbox-net`, atomically updates `proxy/routes.conf`, and hot-reloads Nginx (`nginx -s reload`).
3. **Health Telemetry:** On dashboard refresh, the controller probes every active module's `health_path` concurrently (`asyncio.gather`) and displays live `Healthy` or `Unreachable` badges.
4. **Remove & Purge:** Clicking **Remove** stops and deletes the running container (`rm -f`), removes its image (`rmi -f`), strips its route block from Nginx, and reloads the proxy cleanly.

---

## Adding Your Own Custom Module

Create a new directory under `modules/` (for example, `modules/uuid-gen/`) containing three files:

1. **`manifest.yaml`**
   ```yaml
   name: uuid-gen
   port: 8004
   health_path: /health
   ```
2. **`Containerfile`**
   ```dockerfile
   FROM localhost/stackbox-module-base:latest
   WORKDIR /app
   COPY service.py .
   CMD ["uvicorn", "service:app", "--host", "0.0.0.0", "--port", "8004"]
   ```
3. **`service.py`**
   ```python
   import uuid
   from fastapi import FastAPI

   app = FastAPI()

   @app.get("/")
   def generate():
       return {"uuid": str(uuid.uuid4())}

   @app.get("/health")
   def health():
       return {"status": "ok"}
   ```

Refresh `http://localhost:8080/`—your new module will appear automatically in the dashboard ready to install.

---

## Tech Stack

- **Control Plane & Micro-Apps:** Python 3.12, FastAPI, Uvicorn, HTTPX, PyYAML
- **UI & Templates:** Jinja2, Tailwind CSS
- **Reverse Proxy:** Nginx (Alpine) with dynamic location injection and zero-downtime reloads
- **Container Orchestration:** OCI-compliant runtimes (Podman / Docker), Compose, Bridge Networking
