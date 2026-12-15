import json
from fastapi import FastAPI, Form
from fastapi.responses import HTMLResponse

app = FastAPI()


@app.get("/", response_class=HTMLResponse)
def home(formatted: str = ""):
    return f"""
    <body style="font-family:sans-serif;background:#020617;color:#f8fafc;padding:2rem;">
      <h2>JSON Formatter</h2>
      <form method="post" action="format">
        <textarea name="payload" rows="6" cols="45" placeholder='{{"ok":true}}'></textarea><br/>
        <button type="submit">Format</button>
      </form>
      <pre style="background:#0f172a;padding:1rem;border-radius:6px;">{formatted}</pre>
      <a href="/" style="color:#34d399;">Back to stackBox</a>
    </body>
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