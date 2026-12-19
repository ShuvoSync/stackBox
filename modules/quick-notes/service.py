from html import escape
from fastapi import FastAPI, Form
from fastapi.responses import HTMLResponse

app = FastAPI()
NOTES = ["Container bridge ready"]


@app.get("/", response_class=HTMLResponse)
def home():
    rows = "".join(f"<li>{escape(n)}</li>" for n in NOTES)
    return f"""
    <!DOCTYPE html>
    <html>
    <head>
      <meta name="viewport" content="width=device-width, initial-scale=1.0">
      <title>Quick Notes</title>
      <style>
        * {{ box-sizing: border-box; }}
        body {{ margin: 0; min-height: 100vh; font-family: Inter, system-ui, sans-serif; background: #07111f; color: #e5eef7; }}
        header {{ height: 72px; display: flex; align-items: center; justify-content: space-between; padding: 0 28px; border-bottom: 1px solid rgba(255,255,255,.09); background: #091524; }}
        header a {{ color: #67e8f9; text-decoration: none; font-weight: 700; }}
        main {{ max-width: 800px; margin: 0 auto; padding: 48px 20px; }}
        .panel {{ border: 1px solid rgba(255,255,255,.09); border-radius: 18px; background: #0b1724; padding: 24px; }}
        h1 {{ margin: 0 0 8px; font-size: 28px; }}
        .subtitle {{ color: #8295aa; margin: 0 0 24px; }}
        form {{ display: flex; gap: 10px; }}
        input {{ flex: 1; min-width: 0; border: 1px solid rgba(255,255,255,.11); border-radius: 12px; background: #07111f; color: white; padding: 14px 16px; outline: none; }}
        input:focus {{ border-color: #22d3ee; }}
        button {{ border: 0; border-radius: 12px; background: #22d3ee; color: #07111f; padding: 0 20px; font-weight: 800; cursor: pointer; }}
        ul {{ list-style: none; padding: 0; margin: 20px 0 0; display: grid; gap: 10px; }}
        li {{ border: 1px solid rgba(255,255,255,.08); border-radius: 12px; background: rgba(255,255,255,.025); padding: 14px 16px; }}
        @media (max-width: 600px) {{ form {{ flex-direction: column; }} button {{ height: 46px; }} }}
      </style>
    </head>
    <body>
      <header><strong>stackBox</strong><a href="/">← Back to workspace</a></header>
      <main>
        <div class="panel">
          <h1>Quick Notes</h1>
          <p class="subtitle">Capture short ideas and reminders.</p>
          <form method="post" action="add">
            <input name="note" placeholder="Write a note..." required />
            <button type="submit">Add note</button>
          </form>
          <ul>{rows}</ul>
        </div>
      </main>
    </body>
    </html>
    """


@app.post("/add", response_class=HTMLResponse)
def add_note(note: str = Form(...)):
    NOTES.append(note)
    return home()


@app.get("/health")
def health():
    return {"status": "ok", "module": "quick-notes"}