from html import escape
from fastapi import FastAPI, Form
from fastapi.responses import HTMLResponse

app = FastAPI()
ENTRIES = [("Coffee", 3.50)]


@app.get("/", response_class=HTMLResponse)
def home():
    total = sum(amt for _, amt in ENTRIES)
    rows = "".join(f"<li><span>{escape(name)}</span><strong>${amt:.2f}</strong></li>" for name, amt in ENTRIES)
    return f"""
    <!DOCTYPE html>
    <html>
    <head>
      <meta name="viewport" content="width=device-width, initial-scale=1.0">
      <title>Expense Tracker</title>
      <style>
        * {{ box-sizing: border-box; }}
        body {{ margin: 0; min-height: 100vh; font-family: Inter, system-ui, sans-serif; background: #07111f; color: #e5eef7; }}
        header {{ height: 72px; display: flex; align-items: center; justify-content: space-between; padding: 0 28px; border-bottom: 1px solid rgba(255,255,255,.09); background: #091524; }}
        header a {{ color: #67e8f9; text-decoration: none; font-weight: 700; }}
        main {{ max-width: 900px; margin: 0 auto; padding: 48px 20px; }}
        .summary {{ display: grid; grid-template-columns: 1fr 260px; gap: 16px; }}
        .panel {{ border: 1px solid rgba(255,255,255,.09); border-radius: 18px; background: #0b1724; padding: 24px; }}
        h1 {{ margin: 0 0 8px; }}
        .subtitle {{ color: #8295aa; margin: 0 0 24px; }}
        .total {{ background: linear-gradient(135deg, #155e75, #0e7490); border: 0; display: flex; flex-direction: column; justify-content: center; }}
        .total span {{ color: #cffafe; font-size: 13px; }}
        .total strong {{ margin-top: 8px; font-size: 36px; }}
        form {{ display: grid; grid-template-columns: 1fr 160px auto; gap: 10px; }}
        input {{ min-width: 0; border: 1px solid rgba(255,255,255,.11); border-radius: 12px; background: #07111f; color: white; padding: 14px 16px; outline: none; }}
        input:focus {{ border-color: #22d3ee; }}
        button {{ border: 0; border-radius: 12px; background: #22d3ee; color: #07111f; padding: 0 18px; font-weight: 800; cursor: pointer; }}
        ul {{ list-style: none; padding: 0; margin: 20px 0 0; display: grid; gap: 8px; }}
        li {{ display: flex; justify-content: space-between; border: 1px solid rgba(255,255,255,.08); border-radius: 12px; background: rgba(255,255,255,.025); padding: 14px 16px; }}
        li strong {{ color: #67e8f9; }}
        @media (max-width: 700px) {{ .summary {{ grid-template-columns: 1fr; }} form {{ grid-template-columns: 1fr; }} button {{ height: 46px; }} }}
      </style>
    </head>
    <body>
      <header><strong>stackBox</strong><a href="/">← Back to workspace</a></header>
      <main>
        <div class="summary">
          <div class="panel">
            <h1>Expense Tracker</h1>
            <p class="subtitle">Add and review your spending.</p>
            <form method="post" action="add">
              <input name="name" placeholder="Expense name" required />
              <input name="amount" type="number" step="0.01" placeholder="Amount" required />
              <button type="submit">Add expense</button>
            </form>
          </div>
          <div class="panel total"><span>Current total</span><strong>${total:.2f}</strong></div>
        </div>
        <div class="panel" style="margin-top:16px"><ul>{rows}</ul></div>
      </main>
    </body>
    </html>
    """


@app.post("/add", response_class=HTMLResponse)
def add_entry(name: str = Form(...), amount: float = Form(...)):
    ENTRIES.append((name, amount))
    return home()


@app.get("/health")
def health():
    return {"status": "ok", "module": "expense-tracker"}