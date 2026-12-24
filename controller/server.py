import asyncio
from contextlib import asynccontextmanager
import copy
import json
import logging
import os
import re
import subprocess
from pathlib import Path
from urllib.parse import quote
import httpx
import yaml
from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates

MODULES_DIR = Path("/app/modules")
PROXY_CONF = Path("/app/proxy/routes.conf")
STATE_FILE = Path("/app/state/installed_modules.json")

PROXY_CONTAINER = os.getenv("PROXY_CONTAINER", "stackbox-edge-proxy")
CONTAINER_NETWORK = os.getenv("CONTAINER_NETWORK", "stackbox-net")
CONTAINER_CLI = os.getenv("CONTAINER_CLI", "docker")

SLUG_PATTERN = re.compile(r"^[a-z0-9-]+$")
logger = logging.getLogger(__name__)
FAVICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48">
<rect width="48" height="48" rx="12" fill="#07111f"/>
<path d="M8 15 24 6l16 9v18l-16 9-16-9zM8 15l16 9 16-9M24 24v18" fill="none" stroke="#22d3ee" stroke-linejoin="round" stroke-width="4"/>
</svg>"""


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
    display_name = str(data.get("display_name", name.replace("-", " ").title())).strip()
    port = data.get("port")
    health_path = str(data.get("health_path", "")).strip()
    persistent_data = data.get("persistent_data", False)

    if not name or not SLUG_PATTERN.match(name) or name != clean_slug:
        raise ValueError("manifest 'name' must match the lowercase slug [a-z0-9-].")
    if not display_name:
        raise ValueError("manifest 'display_name' must not be empty.")
    if isinstance(port, bool) or not isinstance(port, int) or not (1024 <= port <= 65535):
        raise ValueError("manifest 'port' must be an integer between 1024 and 65535.")
    if not health_path.startswith("/"):
        raise ValueError("manifest 'health_path' must start with '/'.")
    if not isinstance(persistent_data, bool):
        raise ValueError("manifest 'persistent_data' must be a boolean.")

    return {
        "name": name,
        "display_name": display_name,
        "port": port,
        "health_path": health_path,
        "persistent_data": persistent_data,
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
                    "display_name": entry.name.replace("-", " ").title(),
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


def reconcile_installed_modules(
    installed: dict, manifests: list[dict], existing_containers: set[str]
) -> dict:
    reconciled = {
        slug: meta for slug, meta in installed.items() if slug in existing_containers
    }
    for manifest in manifests:
        slug = manifest["name"]
        if manifest["valid"] and slug in existing_containers and slug not in reconciled:
            reconciled[slug] = {
                "port": manifest["port"],
                "health_path": manifest["health_path"],
                "image": f"localhost/stackbox-{slug}:latest",
            }
    return reconciled


async def probe_health(
    client: httpx.AsyncClient, slug: str, port: int, health_path: str
) -> str:
    try:
        res = await client.get(f"http://{slug}:{port}{health_path}")
    except httpx.TimeoutException:
        return "Starting"
    except httpx.ConnectError:
        return "Starting"
    except httpx.RequestError as exc:
        logger.warning("Health check failed for '%s': %s", slug, exc)
        return "Health check failed"
    return "Healthy" if res.status_code == 200 else f"HTTP {res.status_code}"


def _run_container_sync(
    args: list[str], check: bool = True
) -> subprocess.CompletedProcess:
    return subprocess.run(
        [CONTAINER_CLI, *args],
        check=check,
        capture_output=True,
        text=True,
    )


async def run_container_cmd(
    args: list[str], check: bool = True
) -> subprocess.CompletedProcess:
    return await asyncio.to_thread(_run_container_sync, args, check)


async def get_container_names(*, all_containers: bool = False) -> set[str]:
    args = ["ps"]
    if all_containers:
        args.append("-a")
    args.extend(["--format", "{{.Names}}"])
    result = await run_container_cmd(args, check=False)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "Could not inspect containers.")
    return {
        line.strip() for line in (result.stdout or "").splitlines() if line.strip()
    }


def _render_routes_content(installed: dict) -> str:
    locations = []
    for slug, meta in installed.items():
        port = meta["port"]
        locations.append(
            f"""    location /{slug}/ {{
        proxy_pass http://{slug}:{port}/;
        proxy_http_version 1.1;
        proxy_set_header Connection "";
        proxy_set_header Host $http_host;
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


def _write_proxy_routes_sync(content: str) -> None:
    PROXY_CONF.parent.mkdir(parents=True, exist_ok=True)
    PROXY_CONF.write_text(content)


def _reload_proxy_sync() -> None:
    _run_container_sync(["exec", PROXY_CONTAINER, "nginx", "-s", "reload"])


async def rebuild_proxy_routes(installed: dict) -> None:
    updated = _render_routes_content(installed)
    await asyncio.to_thread(_write_proxy_routes_sync, updated)
    running = await get_container_names()
    if PROXY_CONTAINER in running:
        await asyncio.to_thread(_reload_proxy_sync)


async def get_health_statuses(
    discovered: list[dict], installed: dict, running_modules: set[str]
) -> dict[str, str]:
    active = [
        module
        for module in discovered
        if module["valid"]
        and module["name"] in installed
        and module["name"] in running_modules
    ]
    if not active:
        return {}

    async with httpx.AsyncClient(
        timeout=httpx.Timeout(2.0, connect=1.0)
    ) as client:
        results = await asyncio.gather(
            *[
                probe_health(
                    client, module["name"], module["port"], module["health_path"]
                )
                for module in active
            ]
        )
    return dict(zip([module["name"] for module in active], results))


async def reconcile_state_on_startup() -> None:
    installed = read_store(STATE_FILE, {})
    if not isinstance(installed, dict):
        installed = {}

    try:
        engine = await run_container_cmd(["version"], check=False)
    except FileNotFoundError:
        logger.warning("Container engine client '%s' is unavailable.", CONTAINER_CLI)
        return
    if engine.returncode != 0:
        logger.warning(
            "Container engine is unavailable; keeping saved module state: %s",
            engine.stderr.strip(),
        )
        return

    try:
        existing_containers = await get_container_names(all_containers=True)
        running_containers = await get_container_names()
    except RuntimeError as exc:
        logger.warning("Could not reconcile module state: %s", exc)
        return

    reconciled = reconcile_installed_modules(
        installed, discover_manifests(), existing_containers
    )

    if reconciled != installed:
        write_store(STATE_FILE, reconciled)

    if PROXY_CONF.exists():
        active = {
            slug: meta for slug, meta in reconciled.items() if slug in running_containers
        }
        await rebuild_proxy_routes(active)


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
    installed = read_store(STATE_FILE, {})
    discovered = discover_manifests()
    try:
        engine_res = await run_container_cmd(["version"], check=False)
        engine_connected = engine_res.returncode == 0
    except FileNotFoundError:
        engine_connected = False
    running_modules = set()
    existing_containers = set()
    if engine_connected:
        try:
            running_modules, existing_containers = await asyncio.gather(
                get_container_names(),
                get_container_names(all_containers=True),
            )
        except RuntimeError:
            engine_connected = False
    if engine_connected:
        reconciled = reconcile_installed_modules(
            installed, discovered, existing_containers
        )
        if reconciled != installed:
            write_store(STATE_FILE, reconciled)
            installed = reconciled

    health_map = await get_health_statuses(discovered, installed, running_modules)

    cards = []
    for m in discovered:
        slug = m["name"]
        is_inst = slug in installed
        is_running = slug in running_modules if engine_connected else None
        if not is_inst:
            health = "Invalid Manifest" if not m["valid"] else "Not Added"
        elif not engine_connected:
            health = "Engine unavailable"
        elif not is_running:
            health = "Stopped"
        else:
            health = health_map.get(slug, "Checking")
        cards.append(
            {
                **m,
                "installed": is_inst,
                "running": is_running,
                "health": health,
            }
        )

    available_count = sum(
        module["valid"] and module["name"] not in installed
        for module in discovered
    )
    installed_count = sum(1 for module in discovered if module["name"] in installed)
    running_count = sum(
        module["name"] in installed and module["name"] in running_modules
        for module in discovered
    )

    return templates.TemplateResponse(
        "dashboard.html",
        {
            "request": request,
            "modules": cards,
            "available_count": available_count,
            "installed_count": installed_count,
            "running_count": running_count,
            "engine_status": {
                "connected": engine_connected,
            },
            "error": error,
        },
    )


@app.get("/favicon.ico", include_in_schema=False)
async def favicon():
    return Response(content=FAVICON_SVG, media_type="image/svg+xml")


@app.get("/api/apps/health")
async def app_health_status():
    installed = read_store(STATE_FILE, {})
    discovered = discover_manifests()
    try:
        running_modules = await get_container_names()
    except (FileNotFoundError, RuntimeError) as exc:
        logger.warning("Could not refresh app health: %s", exc)
        return JSONResponse(
            {"error": "Container engine is unavailable."},
            status_code=503,
        )
    return await get_health_statuses(discovered, installed, running_modules)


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
        return RedirectResponse(url=f"/?error={quote(str(exc))}", status_code=303)

    ctx = module_context_path(clean_slug)
    image_ref = f"localhost/stackbox-{clean_slug}:latest"

    try:
        await run_container_cmd(
            ["build", "-f", f"{ctx}/Containerfile", "-t", image_ref, ctx]
        )
        await run_container_cmd(["rm", "-f", clean_slug], check=False)
        run_args = [
            "run",
            "-d",
            "--name",
            clean_slug,
            "--network",
            CONTAINER_NETWORK,
        ]
        if manifest["persistent_data"]:
            run_args.extend(
                ["--volume", f"stackbox-{clean_slug}-data:/app/data"]
            )
        run_args.append(image_ref)
        await run_container_cmd(run_args)

        installed[clean_slug] = {
            "port": port,
            "health_path": health_path,
            "image": image_ref,
        }
        write_store(STATE_FILE, installed)
        running = await get_container_names()
        active = {
            active_slug: meta
            for active_slug, meta in installed.items()
            if active_slug in running
        }
        await rebuild_proxy_routes(active)
        return RedirectResponse(url="/", status_code=303)
    except Exception as exc:
        await run_container_cmd(["rm", "-f", clean_slug], check=False)
        write_store(STATE_FILE, previous_installed)
        if previous_routes is not None:
            try:
                await asyncio.to_thread(_write_proxy_routes_sync, previous_routes)
            except Exception:
                pass
        msg = f"Failed to add '{clean_slug}' (rolled back): {exc}"
        return RedirectResponse(url=f"/?error={quote(msg)}", status_code=303)


@app.post("/modules/start")
async def start_module(slug: str = Form(...)):
    installed = read_store(STATE_FILE, {})
    if not SLUG_PATTERN.fullmatch(slug) or slug not in installed:
        msg = f"App '{slug}' is not installed."
        return RedirectResponse(url=f"/?error={quote(msg)}", status_code=303)

    try:
        await run_container_cmd(["start", slug])
        running = await get_container_names()
        active = {
            active_slug: meta
            for active_slug, meta in installed.items()
            if active_slug in running
        }
        await rebuild_proxy_routes(active)
    except Exception as exc:
        msg = f"Failed to start '{slug}': {exc}"
        return RedirectResponse(url=f"/?error={quote(msg)}", status_code=303)

    return RedirectResponse(url="/", status_code=303)


@app.post("/modules/stop")
async def stop_module(slug: str = Form(...)):
    installed = read_store(STATE_FILE, {})
    if not SLUG_PATTERN.fullmatch(slug) or slug not in installed:
        msg = f"App '{slug}' is not installed."
        return RedirectResponse(url=f"/?error={quote(msg)}", status_code=303)

    try:
        await run_container_cmd(["stop", slug])
        running = await get_container_names()
        active = {
            active_slug: meta
            for active_slug, meta in installed.items()
            if active_slug in running
        }
        await rebuild_proxy_routes(active)
    except Exception as exc:
        msg = f"Failed to stop '{slug}': {exc}"
        return RedirectResponse(url=f"/?error={quote(msg)}", status_code=303)

    return RedirectResponse(url="/", status_code=303)


@app.post("/modules/remove")
async def remove_module(slug: str = Form(...)):
    installed = read_store(STATE_FILE, {})
    if not SLUG_PATTERN.fullmatch(slug) or slug not in installed:
        msg = f"App '{slug}' is not installed."
        return RedirectResponse(url=f"/?error={quote(msg)}", status_code=303)
    info = installed.pop(slug, None)
    write_store(STATE_FILE, installed)

    try:
        await run_container_cmd(["rm", "-f", slug], check=False)
        if info and info.get("image"):
            await run_container_cmd(["rmi", "-f", info["image"]], check=False)

        running = await get_container_names()
        active = {
            active_slug: meta
            for active_slug, meta in installed.items()
            if active_slug in running
        }
        await rebuild_proxy_routes(active)
    except (OSError, RuntimeError, subprocess.CalledProcessError) as exc:
        logger.exception("App '%s' was removed, but cleanup did not finish.", slug)
        detail = (
            exc.stderr.strip()
            if isinstance(exc, subprocess.CalledProcessError) and exc.stderr
            else str(exc)
        )
        msg = f"'{slug}' was removed, but container cleanup or proxy update failed: {detail}"
        return RedirectResponse(url=f"/?error={quote(msg)}", status_code=303)

    return RedirectResponse(url="/", status_code=303)


@app.get("/health")
async def health():
    return {"status": "ok", "service": "stackbox-controller"}


@app.get("/ready")
async def ready():
    try:
        engine = await run_container_cmd(["version"], check=False)
    except FileNotFoundError:
        return JSONResponse(
            {"status": "unavailable", "service": "container-engine"},
            status_code=503,
        )
    if engine.returncode != 0:
        return JSONResponse(
            {"status": "unavailable", "service": "container-engine"},
            status_code=503,
        )
    return {"status": "ok", "service": "container-engine"}
