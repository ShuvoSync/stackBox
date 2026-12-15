from fastapi import FastAPI, Form
from fastapi.responses import HTMLResponse

app = FastAPI()
NOTES = ["Container bridge ready"]


@app.get("/", response_class=HTMLResponse)
def home():
    rows = "".join(f"<li class='py-1'>{n}</li>" for n in NOTES)
    return f"""
    <body style="font-family:sans-serif;background:#020617;color:#f8fafc;padding:2rem;">
      <h2>Quick Notes</h2>
      <form method="post" action="add">
        <input name="note" placeholder="Write a note..." required />
        <button type="submit">Add</button>
      </form>
      <ul>{rows}</ul>
      <a href="/" style="color:#34d399;">Back to stackBox</a>
    </body>
    """


@app.post("/add", response_class=HTMLResponse)
def add_note(note: str = Form(...)):
    NOTES.append(note)
    return home()


@app.get("/health")
def health():
    return {"status": "ok", "module": "quick-notes"}