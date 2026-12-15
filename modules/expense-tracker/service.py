from fastapi import FastAPI, Form
from fastapi.responses import HTMLResponse

app = FastAPI()
ENTRIES = [("Coffee", 3.50)]


@app.get("/", response_class=HTMLResponse)
def home():
    total = sum(amt for _, amt in ENTRIES)
    rows = "".join(f"<li>{name}: ${amt:.2f}</li>" for name, amt in ENTRIES)
    return f"""
    <body style="font-family:sans-serif;background:#020617;color:#f8fafc;padding:2rem;">
      <h2>Expense Tracker (Total: ${total:.2f})</h2>
      <form method="post" action="add">
        <input name="name" placeholder="Item" required />
        <input name="amount" type="number" step="0.01" placeholder="Amount" required />
        <button type="submit">Add</button>
      </form>
      <ul>{rows}</ul>
      <a href="/" style="color:#34d399;">Back to stackBox</a>
    </body>
    """


@app.post("/add", response_class=HTMLResponse)
def add_entry(name: str = Form(...), amount: float = Form(...)):
    ENTRIES.append((name, amount))
    return home()


@app.get("/health")
def health():
    return {"status": "ok", "module": "expense-tracker"}