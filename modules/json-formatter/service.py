import json
from html import escape
from fastapi import FastAPI, Form
from fastapi.responses import HTMLResponse

app = FastAPI()


@app.get("/", response_class=HTMLResponse)
def home(formatted: str = ""):
    formatted = escape(formatted)
    return f"""
    <!DOCTYPE html>
    <html>
    <head>
      <meta name="viewport" content="width=device-width, initial-scale=1.0">
      <title>JSON Formatter</title>
      <style>
        * {{ box-sizing: border-box; }}
        body {{ margin: 0; min-height: 100vh; font-family: Inter, system-ui, sans-serif; background: #07111f; color: #e5eef7; }}
        header {{ height: 72px; display: flex; align-items: center; justify-content: space-between; padding: 0 28px; border-bottom: 1px solid rgba(255,255,255,.09); background: #091524; }}
        header a {{ color: #67e8f9; text-decoration: none; font-weight: 700; }}
        main {{ max-width: 900px; margin: 0 auto; padding: 48px 20px; }}
        .panel {{ border: 1px solid rgba(255,255,255,.09); border-radius: 18px; background: #0b1724; padding: 24px; }}
        h1 {{ margin: 0 0 8px; }}
        .subtitle {{ color: #8295aa; margin: 0 0 24px; }}
        .grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }}
        label {{ display: block; margin-bottom: 8px; color: #94a3b8; font-size: 13px; font-weight: 700; }}
        textarea, pre {{ width: 100%; min-height: 280px; border: 1px solid rgba(255,255,255,.10); border-radius: 12px; background: #07111f; color: #c7f9ff; padding: 16px; font-family: monospace; outline: none; resize: vertical; }}
        textarea:focus {{ border-color: #22d3ee; }}
        pre {{ margin: 0; overflow: auto; white-space: pre-wrap; }}
        button {{ width: 100%; height: 46px; margin-top: 14px; border: 0; border-radius: 12px; background: #22d3ee; color: #07111f; font-weight: 800; cursor: pointer; }}
        @media (max-width: 700px) {{ .grid {{ grid-template-columns: 1fr; }} }}
      </style>
    </head>
    <body>
      <header><strong>stackBox</strong><a href="/">← Back to workspace</a></header>
      <main>
        <div class="panel">
          <h1>JSON Formatter</h1>
          <p class="subtitle">Validate and format JSON instantly.</p>
          <form method="post" action="format">
            <div class="grid">
              <div><label>JSON input</label><textarea name="payload" placeholder='{{"ok":true}}'></textarea></div>
              <div><label>Formatted result</label><pre>{formatted or "Your formatted JSON will appear here."}</pre></div>
            </div>
            <button type="submit">Format JSON</button>
          </form>
        </div>
      </main>
    </body>
    </html>
    """


@app.post("/format", response_class=HTMLResponse)
def format_payload(payload: str = Form(...)):
    try:
        pretty = json.dumps(json.loads(payload), indent=2)
    except Exception as exc:
        pretty = f"Invalid JSON: {exc}"
    return home(pretty)


@app.get("/health")
def health():
    return {"status": "ok", "module": "json-formatter"}