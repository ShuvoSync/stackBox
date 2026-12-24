import json
import secrets
import string
from html import escape
from pathlib import Path
from urllib.parse import quote, urlparse

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

app = FastAPI()

ALPHABET = string.ascii_letters + string.digits
LINKS_FILE = Path("/app/data/links.json")


def load_links() -> dict[str, dict]:
    LINKS_FILE.parent.mkdir(parents=True, exist_ok=True)
    if not LINKS_FILE.exists():
        return {}
    links = json.loads(LINKS_FILE.read_text())
    if not isinstance(links, dict):
        raise ValueError("Stored short links must be a JSON object.")
    return links


def save_links() -> None:
    temporary_file = LINKS_FILE.with_suffix(".json.tmp")
    temporary_file.write_text(json.dumps(LINKS, indent=2))
    temporary_file.replace(LINKS_FILE)


LINKS = load_links()


def normalize_url(raw_url: str) -> str:
    url = raw_url.strip()
    if not url:
        raise ValueError("Please enter a URL.")
    if "://" not in url:
        url = f"https://{url}"
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("Please enter a valid http or https URL.")
    try:
        parsed.port
    except ValueError as exc:
        raise ValueError("Please enter a valid http or https URL.") from exc
    return url


def generate_code() -> str:
    while True:
        code = "".join(secrets.choice(ALPHABET) for _ in range(6))
        if code not in LINKS:
            return code


def render_home(request: Request, short_code: str = "", error: str = "", status_code: int = 200):
    base_url = str(request.base_url).rstrip("/")
    module_prefix = request.url.path.rstrip("/")
    if module_prefix and not module_prefix.endswith("url-shortener"):
        module_prefix = "/url-shortener"
    if not module_prefix:
        module_prefix = "/url-shortener"

    short_url = f"{base_url}{module_prefix}/{short_code}" if short_code else ""
    rows = "".join(
        f"""
        <li>
          <div class="link-info">
            <a href="{escape(module_prefix)}/{escape(code)}" target="_blank" rel="noopener">{escape(module_prefix)}/{escape(code)}</a>
            <span class="target">{escape(item["url"])}</span>
          </div>
          <span class="clicks">{item["clicks"]} click{"s" if item["clicks"] != 1 else ""}</span>
        </li>
        """
        for code, item in reversed(list(LINKS.items()))
    )
    links_html = f'<ul>{rows}</ul>' if rows else '<p class="empty">No links shortened yet.</p>'
    error_html = f'<div class="error">{escape(error)}</div>' if error else ""
    result_html = (
        f"""
        <div class="result">
          <span>Short link</span>
          <a href="{escape(short_url)}" target="_blank" rel="noopener">{escape(short_url)}</a>
        </div>
        """
        if short_url
        else ""
    )

    return HTMLResponse(
        f"""
    <!DOCTYPE html>
    <html>
    <head>
      <meta name="viewport" content="width=device-width, initial-scale=1.0">
      <link rel="icon" href="/favicon.ico" type="image/svg+xml">
      <title>URL Shortener | StackBox</title>
      <style>
        * {{ box-sizing: border-box; }}
        body {{ margin: 0; min-height: 100vh; font-family: Inter, system-ui, sans-serif; background: #07111f; color: #e5eef7; }}
        header {{ height: 72px; display: flex; align-items: center; justify-content: space-between; padding: 0 28px; border-bottom: 1px solid rgba(255,255,255,.09); background: #091524; }}
        header a {{ color: #67e8f9; text-decoration: none; font-weight: 700; }}
        .brand {{ display: flex; align-items: center; gap: 10px; font-weight: 800; }}
        .brand-mark {{ width: 32px; height: 32px; display: grid; place-items: center; border-radius: 10px; background: linear-gradient(135deg, #22d3ee, #0ea5e9); color: #07111f; }}
        .brand-mark svg {{ width: 20px; height: 20px; }}
        main {{ max-width: 900px; margin: 0 auto; padding: 48px 20px; }}
        .panel {{ border: 1px solid rgba(255,255,255,.09); border-radius: 18px; background: #0b1724; padding: 24px; }}
        h1 {{ margin: 0 0 8px; }}
        .subtitle {{ color: #8295aa; margin: 0 0 24px; }}
        form {{ display: flex; gap: 10px; }}
        input {{ flex: 1; min-width: 0; border: 1px solid rgba(255,255,255,.11); border-radius: 12px; background: #07111f; color: white; padding: 14px 16px; outline: none; }}
        input:focus {{ border-color: #22d3ee; }}
        button {{ border: 0; border-radius: 12px; background: #22d3ee; color: #07111f; padding: 0 20px; font-weight: 800; cursor: pointer; }}
        .error {{ margin-top: 14px; border: 1px solid rgba(251,113,133,.3); border-radius: 12px; background: rgba(251,113,133,.1); color: #fecdd3; padding: 12px 16px; font-size: 14px; }}
        .result {{ margin-top: 16px; display: flex; flex-direction: column; gap: 6px; border: 1px solid rgba(34,211,238,.3); border-radius: 12px; background: rgba(34,211,238,.08); padding: 14px 16px; }}
        .result span {{ color: #94a3b8; font-size: 12px; font-weight: 700; text-transform: uppercase; letter-spacing: .08em; }}
        .result a {{ color: #67e8f9; word-break: break-all; font-weight: 700; }}
        ul {{ list-style: none; padding: 0; margin: 20px 0 0; display: grid; gap: 10px; }}
        li {{ display: flex; align-items: center; justify-content: space-between; gap: 16px; border: 1px solid rgba(255,255,255,.08); border-radius: 12px; background: rgba(255,255,255,.025); padding: 14px 16px; }}
        .link-info {{ display: flex; flex-direction: column; gap: 4px; min-width: 0; }}
        .link-info a {{ color: #67e8f9; font-weight: 700; text-decoration: none; }}
        .target {{ color: #94a3b8; font-size: 13px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }}
        .clicks {{ flex-shrink: 0; color: #94a3b8; font-size: 12px; }}
        .empty {{ margin: 20px 0 0; color: #8295aa; font-size: 14px; }}
        @media (max-width: 600px) {{ form {{ flex-direction: column; }} button {{ height: 46px; }} li {{ flex-direction: column; align-items: flex-start; }} }}
      </style>
    </head>
    <body>
      <header><div class="brand"><span class="brand-mark" aria-hidden="true"><svg viewBox="0 0 48 48" fill="none" stroke="currentColor" stroke-linejoin="round" stroke-width="4"><path d="M8 15 24 6l16 9v18l-16 9-16-9zM8 15l16 9 16-9M24 24v18"/></svg></span>StackBox</div><a href="/">← Back to workspace</a></header>
      <main>
        <div class="panel">
          <h1>URL Shortener</h1>
          <p class="subtitle">Short links run on this StackBox instance. Keep it running to use them. For a local destination, include its port (for example, http://localhost:8080/quick-notes/).</p>
          <form method="post" action="shorten">
            <input name="url" type="text" placeholder="https://example.com/very/long/path" required />
            <button type="submit">Shorten</button>
          </form>
          {error_html}
          {result_html}
        </div>
        <div class="panel" style="margin-top:16px">
          <h1 style="font-size:20px">Recent links</h1>
          {links_html}
        </div>
      </main>
    </body>
    </html>
        """,
        status_code=status_code,
    )


@app.get("/", response_class=HTMLResponse)
def home(request: Request, created: str = "", error: str = ""):
    return render_home(
        request,
        short_code=created if created in LINKS else "",
        error=error,
    )


@app.post("/shorten", response_class=HTMLResponse)
def shorten(request: Request, url: str = Form(...)):
    try:
        normalized = normalize_url(url)
    except ValueError as exc:
        return RedirectResponse(
            url=f"./?error={quote(str(exc))}",
            status_code=303,
        )

    for code, item in LINKS.items():
        if item["url"] == normalized:
            return RedirectResponse(url=f"./?created={code}", status_code=303)

    code = generate_code()
    LINKS[code] = {"url": normalized, "clicks": 0}
    save_links()
    return RedirectResponse(url=f"./?created={code}", status_code=303)


@app.get("/health")
def health():
    return {"status": "ok", "module": "url-shortener"}


@app.get("/{code}")
def redirect(code: str):
    item = LINKS.get(code)
    if not item:
        return HTMLResponse(
            "<h1>Short link not found</h1><p><a href='./'>Back to URL shortener</a></p>",
            status_code=404,
        )
    item["clicks"] += 1
    save_links()
    return RedirectResponse(url=item["url"], status_code=307)
