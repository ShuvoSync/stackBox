import asyncio
from contextlib import asynccontextmanager
import copy
import json
import os
import re
import subprocess
from pathlib import Path
import httpx
import yaml
from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

MODULES_DIR = Path("/app/modules")
PROXY_CONF = Path("/app/proxy/routes.conf")
STATE_FILE = Path("/app/state/installed_modules.json")
VAULT_FILE = Path("/app/state/vault.json")

HOST_STACKBOX_DIR = os.getenv("HOST_STACKBOX_DIR", "")
PROXY_CONTAINER = os.getenv("PROXY_CONTAINER", "stackbox-edge-proxy")
CONTAINER_NETWORK = os.getenv("CONTAINER_NETWORK", "stackbox-net")

SLUG_PATTERN = re.compile(r"^[a-z0-9-]+$")


def read_store(path: Path, fallback):
    if not path.exists():
        return fallback
    return json.loads(path.read_text())


def write_store(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(f"{path.suffix}.tmp")
    tmp_path.write_text(json.dumps(data, indent=2))
    os.replace(tmp_path, path)


def load_and_validate_manifest(folder_slug: str) -> dict:
    clean_slug = re.sub(r"[^a-z0-9-]", "", folder_slug.lower())
    module_dir = MODULES_DIR / clean_slug
    manifest_path = module_dir / "manifest.yaml"
    containerfile_path = module_dir / "Containerfile"

    if not module_dir.is_dir():
        raise ValueError(f"Module directory '{clean_slug}' not found.")
    if not manifest_path.is_file():
        raise ValueError(f"Missing manifest.yaml in '{clean_slug}'.")
    if not containerfile_path.is_file():
        raise ValueError(f"Missing Containerfile in '{clean_slug}'.")

    data = yaml.safe_load(manifest_path.read_text())
    if not isinstance(data, dict):
        raise ValueError("manifest.yaml must contain a key-value mapping.")

    name = str(data.get("name", "")).strip()
    port = data.get("port")
    health_path = str(data.get("health_path", "")).strip()

    if not name or not SLUG_PATTERN.match(name) or name != clean_slug:
        raise ValueError("manifest 'name' must match the lowercase slug [a-z0-9-].")
    if isinstance(port, bool) or not isinstance(port, int) or not (1024 <= port <= 65535):
        raise ValueError("manifest 'port' must be an integer between 1024 and 65535.")
    if not health_path.startswith("/"):
        raise ValueError("manifest 'health_path' must start with '/'.")

    return {
        "name": name,
        "port": port,
        "health_path": health_path,
    }


def discover_manifests() -> list[dict]:
    manifests = []
    if not MODULES_DIR.exists():
        return manifests
    for entry in sorted(MODULES_DIR.iterdir()):
        if not entry.is_dir() or entry.name == "base":
            continue
        try:
            manifest = load_and_validate_manifest(entry.name)
            manifests.append({**manifest, "valid": True, "error": None})
        except ValueError as exc:
            manifests.append(
                {
                    "name": entry.name,
                    "port": None,
                    "health_path": "/health",
                    "valid": False,
                    "error": str(exc),
                }
            )
    return manifests


def check_port_conflict(installed: dict, slug: str, port: int) -> None:
    for active_slug, meta in installed.items():
        if active_slug != slug and meta.get("port") == port:
            raise ValueError(
                f"Port {port} is already in use by active module '{active_slug}'."
            )


async def probe_health(
    client: httpx.AsyncClient, slug: str, port: int, health_path: str
) -> str:
    try:
        res = await client.get(f"http://{slug}:{port}{health_path}")
        return "Healthy" if res.status_code == 200 else f"HTTP {res.status_code}"
    except Exception:
        return "Unreachable"


def _run_container_sync(args: list[str], check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["podman", *args],
        check=check,
        capture_output=True,
        text=True,
    )


async def run_container_cmd(args: list[str], check: bool = True) -> subprocess.CompletedProcess:
    return await asyncio.to_thread(_run_container_sync, args, check)


def _render_routes_content(installed: dict) -> str:
    locations = []
    for slug, meta in installed.items():
        port = meta["port"]
        locations.append(
            f"""    location /{slug}/ {{
        proxy_pass http://{slug}:{port}/;
        proxy_http_version 1.1;
        proxy_set_header Connection "";
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
    }}"""
        )
    raw = PROXY_CONF.read_text()
    start_marker = "# STACKBOX_MODULES_START"
    end_marker = "# STACKBOX_MODULES_END"
    start_marker_index = raw.find(start_marker)
    end_marker_index = raw.find(end_marker)

    if start_marker_index == -1 or end_marker_index == -1:
        closing_brace = raw.rfind("\n}")
        if closing_brace == -1:
            raise ValueError("Proxy route markers are missing.")
        marker_block = (
            f"\n    {start_marker}\n"
            + "\n".join(locations)
            + f"\n    {end_marker}"
        )
        return raw[:closing_brace] + marker_block + raw[closing_brace:]

    start_line_start = raw.rfind("\n", 0, start_marker_index) + 1
    end_line_start = raw.rfind("\n", 0, end_marker_index) + 1
    end_line_end = raw.find("\n", end_marker_index)
    if end_line_end == -1:
        end_line_end = len(raw)

    marker_block = (
        f"    {start_marker}\n"
        + "\n".join(locations)
        + f"\n    {end_marker}"
    )
    return raw[:start_line_start] + marker_block + raw[end_line_end:]


def _write_and_reload_proxy_sync(content: str) -> None:
    PROXY_CONF.parent.mkdir(parents=True, exist_ok=True)
    tmp_conf = PROXY_CONF.with_suffix(".conf.tmp")
    tmp_conf.write_text(content)
    os.replace(tmp_conf, PROXY_CONF)


def _recreate_proxy_sync() -> None:
    host_proxy_conf = (
        f"{HOST_STACKBOX_DIR}/proxy/routes.conf"
        if HOST_STACKBOX_DIR
        else str(PROXY_CONF)
    )
    _run_container_sync(["rm", "-f", PROXY_CONTAINER], check=False)
    _run_container_sync(
        [
            "run",
            "-d",
            "--name",
            PROXY_CONTAINER,
            "-p",
            "8080:80",
            "-v",
            f"{host_proxy_conf}:/etc/nginx/conf.d/default.conf:Z",
            "--network",
            CONTAINER_NETWORK,
            "docker.io/library/nginx:alpine",
        ]
    )


async def rebuild_proxy_routes(installed: dict) -> None:
    updated = _render_routes_content(installed)
    await asyncio.to_thread(_write_and_reload_proxy_sync, updated)
    async def recreate_after_response() -> None:
        await asyncio.sleep(0.5)
        await asyncio.to_thread(_recreate_proxy_sync)

    asyncio.create_task(recreate_after_response())


async def reconcile_state_on_startup() -> None:
    installed = read_store(STATE_FILE, {})
    if not isinstance(installed, dict):
        installed = {}

    ps_res = await run_container_cmd(
        ["ps", "-a", "--format", "{{.Names}}"], check=False
    )
    existing_containers = {
        line.strip() for line in (ps_res.stdout or "").splitlines() if line.strip()
    }

    reconciled = {
        slug: meta for slug, meta in installed.items() if slug in existing_containers
    }

    if reconciled != installed:
        write_store(STATE_FILE, reconciled)

    if PROXY_CONF.exists():
        try:
            await rebuild_proxy_routes(reconciled)
        except Exception:
            pass


@asynccontextmanager
async def lifespan(app: FastAPI):
    await reconcile_state_on_startup()
    yield


app = FastAPI(lifespan=lifespan)
templates = Jinja2Templates(directory="templates")


def module_context_path(slug: str) -> str:
    return str(MODULES_DIR / slug)


@app.get("/", response_class=HTMLResponse)
async def index(request: Request, error: str | None = None):
    snippets = read_store(
        VAULT_FILE,
        [{"label": "Inspect Network", "snippet": "podman network inspect stackbox-net"}],
    )
    installed = read_store(STATE_FILE, {})
    discovered = discover_manifests()

    health_map: dict[str, str] = {}
    active_valid = [m for m in discovered if m["valid"] and m["name"] in installed]
    if active_valid:
        async with httpx.AsyncClient(timeout=0.5) as client:
            tasks = [
                probe_health(client, m["name"], m["port"], m["health_path"])
                for m in active_valid
            ]
            results = await asyncio.gather(*tasks)
            health_map = dict(zip([m["name"] for m in active_valid], results))

    cards = []
    for m in discovered:
        slug = m["name"]
        is_inst = slug in installed
        cards.append(
            {
                **m,
                "installed": is_inst,
                "health": (
                    health_map.get(slug, "Not Added")
                    if is_inst
                    else ("Invalid Manifest" if not m["valid"] else "Not Added")
                ),
            }
        )

    return templates.TemplateResponse(
        "dashboard.html",
        {
            "request": request,
            "snippets": snippets,
            "modules": cards,
            "active_modules": list(installed.keys()),
            "error": error,
        },
    )


@app.post("/vault/add")
async def add_vault_item(label: str = Form(...), snippet: str = Form(...)):
    snippets = read_store(VAULT_FILE, [])
    snippets.append({"label": label, "snippet": snippet})
    write_store(VAULT_FILE, snippets)
    return RedirectResponse(url="/", status_code=303)


@app.post("/modules/add")
async def add_module(slug: str = Form(...)):
    installed = read_store(STATE_FILE, {})
    previous_installed = copy.deepcopy(installed)
    previous_routes = PROXY_CONF.read_text() if PROXY_CONF.exists() else None

    try:
        manifest = load_and_validate_manifest(slug)
        clean_slug = manifest["name"]
        port = manifest["port"]
        health_path = manifest["health_path"]
        check_port_conflict(installed, clean_slug, port)
    except ValueError as exc:
        return RedirectResponse(url=f"/?error={exc}", status_code=303)

    ctx = module_context_path(clean_slug)
    image_ref = f"localhost/stackbox-{clean_slug}:latest"

    try:
        await run_container_cmd(
            ["build", "-f", f"{ctx}/Containerfile", "-t", image_ref, ctx]
        )
        await run_container_cmd(["rm", "-f", clean_slug], check=False)
        await run_container_cmd(
            [
                "run",
                "-d",
                "--name",
                clean_slug,
                "--network",
                CONTAINER_NETWORK,
                image_ref,
            ]
        )

        installed[clean_slug] = {
            "port": port,
            "health_path": health_path,
            "image": image_ref,
        }
        write_store(STATE_FILE, installed)
        await rebuild_proxy_routes(installed)
        return RedirectResponse(url="/", status_code=303)
    except Exception as exc:
        await run_container_cmd(["rm", "-f", clean_slug], check=False)
        write_store(STATE_FILE, previous_installed)
        if previous_routes is not None:
            try:
                await asyncio.to_thread(_write_and_reload_proxy_sync, previous_routes)
            except Exception:
                pass
        msg = f"Failed to add '{clean_slug}' (rolled back): {exc}"
        return RedirectResponse(url=f"/?error={msg}", status_code=303)


@app.post("/modules/remove")
async def remove_module(slug: str = Form(...)):
    installed = read_store(STATE_FILE, {})
    info = installed.pop(slug, None)
    write_store(STATE_FILE, installed)

    await run_container_cmd(["rm", "-f", slug], check=False)
    if info and info.get("image"):
        await run_container_cmd(["rmi", "-f", info["image"]], check=False)

    await rebuild_proxy_routes(installed)
    return RedirectResponse(url="/", status_code=303)


@app.get("/health")
async def health():
    return {"status": "ok", "service": "stackbox-controller"}
