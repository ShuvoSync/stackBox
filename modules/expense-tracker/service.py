import csv
import io
import json
import os
import secrets
from datetime import date as Date
from html import escape
from pathlib import Path

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

app = FastAPI()

DATA_DIR = Path(os.getenv("STACKBOX_DATA_DIR", Path(__file__).resolve().parent / "data"))
DATA_FILE = DATA_DIR / "state.json"

CATEGORIES = ["Food", "Transport", "Bills", "Shopping", "Entertainment", "Health", "Other"]
CATEGORY_COLORS = {
    "Food": "#fb7185",
    "Transport": "#38bdf8",
    "Bills": "#fbbf24",
    "Shopping": "#c084fc",
    "Entertainment": "#34d399",
    "Health": "#f472b6",
    "Other": "#94a3b8",
}


def load_state() -> dict:
    if DATA_FILE.exists():
        try:
            data = json.loads(DATA_FILE.read_text())
            if isinstance(data, dict):
                data.setdefault("expenses", [])
                data.setdefault("budget", 0.0)
                return data
        except Exception:
            pass
    return {"expenses": [], "budget": 0.0}


def save_state(state: dict) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp = DATA_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2))
    os.replace(tmp, DATA_FILE)


def money(value: float) -> str:
    return f"${value:,.2f}"


def pretty_date(value: str) -> str:
    try:
        d = Date.fromisoformat(value)
        return d.strftime("%b %d, %Y")
    except Exception:
        return value


@app.get("/", response_class=HTMLResponse)
def home(request: Request, category: str = "", q: str = ""):
    state = load_state()
    expenses = state["expenses"]
    budget = float(state.get("budget") or 0)
    today = Date.today()
    current_month = today.strftime("%Y-%m")
    month_expenses = [e for e in expenses if str(e.get("date", "")).startswith(current_month)]
    month_total = sum(float(e["amount"]) for e in month_expenses)

    query = q.strip().lower()
    filtered = []
    for item in sorted(expenses, key=lambda e: (e.get("date", ""), e.get("id", "")), reverse=True):
        if category and category != "All" and item.get("category") != category:
            continue
        haystack = " ".join(
            str(item.get(k, "")) for k in ("title", "note", "category")
        ).lower()
        if query and query not in haystack:
            continue
        filtered.append(item)

    category_totals: dict[str, float] = {}
    for item in month_expenses:
        cat = item.get("category") or "Other"
        category_totals[cat] = category_totals.get(cat, 0.0) + float(item["amount"])
    breakdown = sorted(category_totals.items(), key=lambda pair: pair[1], reverse=True)
    breakdown_max = breakdown[0][1] if breakdown else 1
    breakdown_html = "".join(
        f"""
        <div class="cat-row">
          <div class="cat-head">
            <span><i style="background:{CATEGORY_COLORS.get(cat, '#94a3b8')}"></i>{escape(cat)}</span>
            <strong>{money(total)}</strong>
          </div>
          <div class="bar"><span style="width:{max(4, total / breakdown_max * 100):.1f}%;background:{CATEGORY_COLORS.get(cat, '#94a3b8')}"></span></div>
        </div>
        """
        for cat, total in breakdown
    ) or '<p class="muted">No spending recorded this month yet.</p>'

    budget_pct = min(100, (month_total / budget * 100)) if budget > 0 else 0
    remaining = budget - month_total if budget > 0 else 0
    budget_text = (
        f"{money(remaining)} left of {money(budget)}"
        if budget > 0 and remaining >= 0
        else (f"{money(abs(remaining))} over budget" if budget > 0 else "No monthly budget set")
    )
    budget_class = "over" if budget > 0 and remaining < 0 else ""

    rows = "".join(
        f"""
        <article class="tx">
          <div class="tx-dot" style="background:{CATEGORY_COLORS.get(item.get('category', 'Other'), '#94a3b8')}"></div>
          <div class="tx-main">
            <div class="tx-title">{escape(str(item.get('title', '')))}</div>
            <div class="tx-meta">
              <span class="badge" style="border-color:{CATEGORY_COLORS.get(item.get('category', 'Other'), '#94a3b8')}55;color:{CATEGORY_COLORS.get(item.get('category', 'Other'), '#94a3b8')}">{escape(str(item.get('category', 'Other')))}</span>
              <span>{escape(pretty_date(str(item.get('date', ''))))}</span>
              {f'<span class="tx-note">{escape(str(item.get("note", "")))}</span>' if item.get("note") else ""}
            </div>
          </div>
          <div class="tx-amount">{money(float(item.get('amount', 0)))}</div>
          <form method="post" action="expenses/{escape(str(item.get('id', '')))}/delete" onsubmit="return confirm('Delete this expense?')">
            <button class="delete-btn" type="submit" title="Delete expense">×</button>
          </form>
        </article>
        """
        for item in filtered
    ) or """
        <div class="empty">
          <div class="empty-icon">¢</div>
          <h3>No expenses found</h3>
          <p>Add your first expense or adjust the filters.</p>
        </div>
    """

    chips = ['<a class="chip {}" href="./?q={}">All</a>'.format(
        "active" if not category or category == "All" else "", escape(query)
    )]
    for cat in CATEGORIES:
        active = "active" if category == cat else ""
        chips.append(
            f'<a class="chip {active}" href="./?category={escape(cat)}&q={escape(query)}">{escape(cat)}</a>'
        )
    chips_html = "".join(chips)

    category_options = "".join(
        f'<option value="{cat}" {"selected" if cat == (category or "") else ""}>{cat}</option>'
        for cat in CATEGORIES
    )

    html = f"""
    <!DOCTYPE html>
    <html lang="en">
    <head>
      <meta charset="utf-8">
      <meta name="viewport" content="width=device-width, initial-scale=1.0">
      <link rel="icon" href="/favicon.ico" type="image/svg+xml">
      <title>Expense Tracker | StackBox</title>
      <style>
        * {{ box-sizing: border-box; }}
        :root {{ color-scheme: dark; }}
        body {{ margin: 0; min-height: 100vh; font-family: Inter, ui-sans-serif, system-ui, sans-serif; background: radial-gradient(1200px 600px at 85% -10%, rgba(34,211,238,.13), transparent 60%), #07111f; color: #e5eef7; }}
        header {{ height: 68px; display: flex; align-items: center; justify-content: space-between; padding: 0 26px; border-bottom: 1px solid rgba(255,255,255,.08); background: rgba(9,21,36,.85); backdrop-filter: blur(12px); position: sticky; top: 0; z-index: 10; }}
        .brand {{ display: flex; align-items: center; gap: 10px; font-weight: 800; }}
        .brand-mark {{ width: 32px; height: 32px; border-radius: 10px; display: grid; place-items: center; background: linear-gradient(135deg, #22d3ee, #0ea5e9); color: #07111f; font-size: 13px; }}
        header a.back {{ color: #67e8f9; text-decoration: none; font-weight: 700; font-size: 13px; }}
        main {{ max-width: 1150px; margin: 0 auto; padding: 34px 20px 60px; }}
        .hero {{ display: flex; flex-wrap: wrap; align-items: flex-end; justify-content: space-between; gap: 16px; margin-bottom: 24px; }}
        .hero h1 {{ margin: 0; font-size: clamp(26px, 4vw, 34px); letter-spacing: -.02em; }}
        .hero p {{ margin: 8px 0 0; color: #8aa0b8; font-size: 14px; }}
        .hero-pill {{ display: flex; align-items: center; gap: 10px; border: 1px solid rgba(255,255,255,.09); background: rgba(255,255,255,.035); padding: 10px 14px; border-radius: 14px; font-size: 13px; color: #a9bdd3; }}
        .hero-pill strong {{ color: #67e8f9; font-size: 15px; }}
        .layout {{ display: grid; grid-template-columns: minmax(0, 1.65fr) minmax(300px, 1fr); gap: 20px; align-items: start; }}
        .panel {{ border: 1px solid rgba(255,255,255,.08); border-radius: 20px; background: linear-gradient(180deg, rgba(15,31,52,.95), rgba(10,23,39,.95)); padding: 22px; box-shadow: 0 18px 45px rgba(0,0,0,.22); }}
        .panel-head {{ display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 16px; }}
        .panel-head h2 {{ margin: 0; font-size: 17px; }}
        .muted {{ color: #7f95ad; font-size: 13px; margin: 0; }}
        .filters {{ display: grid; gap: 12px; margin-bottom: 14px; }}
        .search-row {{ display: flex; gap: 8px; }}
        .search-row input {{ flex: 1; }}
        input, select, textarea {{ width: 100%; border: 1px solid rgba(255,255,255,.1); border-radius: 12px; background: #07111f; color: #e5eef7; padding: 12px 14px; font: inherit; font-size: 14px; outline: none; transition: border-color .15s, box-shadow .15s; }}
        input:focus, select:focus, textarea:focus {{ border-color: #22d3ee; box-shadow: 0 0 0 3px rgba(34,211,238,.12); }}
        input::placeholder, textarea::placeholder {{ color: #5d7188; }}
        .chips {{ display: flex; gap: 7px; flex-wrap: wrap; }}
        .chip {{ font-size: 12px; font-weight: 700; text-decoration: none; color: #94a3b8; border: 1px solid rgba(255,255,255,.09); padding: 6px 11px; border-radius: 999px; background: rgba(255,255,255,.02); }}
        .chip:hover {{ color: #e5eef7; border-color: rgba(255,255,255,.2); }}
        .chip.active {{ color: #07111f; background: #22d3ee; border-color: #22d3ee; }}
        .tx-list {{ display: grid; gap: 9px; }}
        .tx {{ display: flex; align-items: center; gap: 12px; border: 1px solid rgba(255,255,255,.07); border-radius: 14px; padding: 13px 14px; background: rgba(255,255,255,.022); transition: border-color .15s, transform .15s; }}
        .tx:hover {{ border-color: rgba(34,211,238,.28); transform: translateY(-1px); }}
        .tx-dot {{ width: 10px; height: 10px; border-radius: 999px; flex-shrink: 0; box-shadow: 0 0 12px currentColor; }}
        .tx-main {{ flex: 1; min-width: 0; }}
        .tx-title {{ font-weight: 700; font-size: 14px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
        .tx-meta {{ display: flex; align-items: center; flex-wrap: wrap; gap: 7px; margin-top: 5px; color: #7f95ad; font-size: 12px; }}
        .tx-note {{ color: #a9bdd3; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; max-width: 180px; }}
        .badge {{ border: 1px solid; border-radius: 999px; padding: 2px 8px; font-size: 11px; font-weight: 700; }}
        .tx-amount {{ font-weight: 800; font-size: 15px; color: #f8fafc; }}
        .delete-btn {{ width: 30px; height: 30px; border-radius: 9px; border: 1px solid rgba(251,113,133,.22); background: transparent; color: #fb7185; font-size: 17px; line-height: 1; cursor: pointer; }}
        .delete-btn:hover {{ background: rgba(251,113,133,.12); }}
        .empty {{ text-align: center; padding: 42px 20px; border: 1px dashed rgba(255,255,255,.1); border-radius: 14px; }}
        .empty-icon {{ width: 46px; height: 46px; margin: 0 auto 12px; border-radius: 14px; display: grid; place-items: center; font-weight: 800; background: rgba(34,211,238,.12); color: #67e8f9; }}
        .empty h3 {{ margin: 0 0 6px; font-size: 15px; }}
        .empty p {{ margin: 0; color: #7f95ad; font-size: 13px; }}
        .side {{ display: grid; gap: 20px; }}
        .total-card {{ position: relative; overflow: hidden; border-radius: 20px; padding: 22px; border: 1px solid rgba(34,211,238,.25); background: linear-gradient(145deg, #0e4a61, #0b2d44 62%, #0b1c31); }}
        .total-card::after {{ content: ""; position: absolute; width: 170px; height: 170px; border-radius: 999px; right: -60px; top: -70px; background: rgba(125,211,252,.16); filter: blur(8px); }}
        .total-label {{ font-size: 11px; font-weight: 800; letter-spacing: .12em; text-transform: uppercase; color: #a5f3fc; }}
        .total-amount {{ font-size: 36px; font-weight: 850; letter-spacing: -.03em; margin-top: 6px; }}
        .total-sub {{ color: #bae6fd; font-size: 12px; margin-top: 3px; }}
        .progress {{ height: 8px; border-radius: 999px; background: rgba(7,17,31,.45); overflow: hidden; margin-top: 16px; }}
        .progress span {{ display: block; height: 100%; border-radius: inherit; background: linear-gradient(90deg, #22d3ee, #a5f3fc); }}
        .progress.over span {{ background: linear-gradient(90deg, #fb7185, #fda4af); }}
        .budget-line {{ display: flex; justify-content: space-between; gap: 10px; margin-top: 8px; font-size: 12px; color: #d7f3ff; }}
        .budget-line strong {{ color: white; }}
        .stats {{ display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }}
        .stat {{ border: 1px solid rgba(255,255,255,.08); border-radius: 14px; padding: 13px; background: rgba(255,255,255,.025); }}
        .stat span {{ display: block; font-size: 11px; text-transform: uppercase; letter-spacing: .08em; color: #7f95ad; font-weight: 800; }}
        .stat strong {{ display: block; margin-top: 4px; font-size: 17px; }}
        .cat-row {{ margin-top: 12px; }}
        .cat-row:first-child {{ margin-top: 0; }}
        .cat-head {{ display: flex; justify-content: space-between; font-size: 13px; margin-bottom: 6px; }}
        .cat-head span {{ display: inline-flex; align-items: center; gap: 7px; color: #c8d7e8; }}
        .cat-head i {{ width: 8px; height: 8px; border-radius: 999px; display: inline-block; }}
        .cat-head strong {{ font-size: 12px; color: #e5eef7; }}
        .bar {{ height: 6px; border-radius: 999px; background: rgba(255,255,255,.06); overflow: hidden; }}
        .bar span {{ display: block; height: 100%; border-radius: inherit; }}
        .form-grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 11px; }}
        .field {{ display: grid; gap: 6px; }}
        .field.full {{ grid-column: 1 / -1; }}
        .field label {{ font-size: 11px; font-weight: 800; letter-spacing: .07em; text-transform: uppercase; color: #8aa0b8; }}
        .btn {{ width: 100%; height: 44px; margin-top: 12px; border: 0; border-radius: 12px; background: linear-gradient(135deg, #22d3ee, #38bdf8); color: #07111f; font-weight: 850; font-size: 14px; cursor: pointer; transition: transform .15s, filter .15s; }}
        .btn:hover {{ transform: translateY(-1px); filter: brightness(1.06); }}
        .ghost-btn {{ border: 1px solid rgba(255,255,255,.12); border-radius: 10px; background: rgba(255,255,255,.03); color: #c8d7e8; padding: 7px 11px; font-size: 12px; font-weight: 700; cursor: pointer; text-decoration: none; }}
        .ghost-btn:hover {{ border-color: rgba(34,211,238,.45); color: #67e8f9; }}
        .budget-form {{ display: flex; gap: 8px; margin-top: 14px; }}
        .budget-form input {{ padding: 10px 12px; }}
        .budget-form button {{ border: 0; border-radius: 11px; background: #22d3ee; color: #07111f; font-weight: 800; padding: 0 14px; cursor: pointer; white-space: nowrap; }}
        @media (max-width: 860px) {{ .layout {{ grid-template-columns: 1fr; }} }}
        @media (max-width: 560px) {{ header {{ padding: 0 16px; }} .form-grid {{ grid-template-columns: 1fr; }} .tx-note {{ display: none; }} .hero-pill {{ width: 100%; justify-content: space-between; }} }}
      </style>
    </head>
    <body>
      <header>
        <div class="brand"><span class="brand-mark" aria-hidden="true"><svg viewBox="0 0 48 48" width="20" height="20" fill="none" stroke="currentColor" stroke-linejoin="round" stroke-width="4"><path d="M8 15 24 6l16 9v18l-16 9-16-9zM8 15l16 9 16-9M24 24v18"/></svg></span>StackBox</div>
        <a class="back" href="/">← Back to workspace</a>
      </header>
      <main>
        <div class="hero">
          <div>
            <h1>Expense Tracker</h1>
            <p>Track spending, set a monthly budget, and see where your money goes.</p>
          </div>
          <div class="hero-pill"><span>Month</span><strong>{today.strftime('%B %Y')}</strong></div>
        </div>

        <div class="layout">
          <div class="panel">
            <div class="panel-head">
              <div>
                <h2>Transactions</h2>
                <p class="muted">{len(filtered)} shown · {len(expenses)} total</p>
              </div>
              <a class="ghost-btn" href="export.csv">Export CSV</a>
            </div>
            <div class="filters">
              <form class="search-row" method="get" action="./">
                <input name="q" value="{escape(q)}" placeholder="Search expenses or notes..." />
                {f'<input type="hidden" name="category" value="{escape(category)}" />' if category else ''}
                <button class="ghost-btn" type="submit">Search</button>
              </form>
              <div class="chips">{chips_html}</div>
            </div>
            <div class="tx-list">{rows}</div>
          </div>

          <div class="side">
            <section class="total-card">
              <div class="total-label">Spent in {today.strftime('%B')}</div>
              <div class="total-amount">{money(month_total)}</div>
              <div class="total-sub">{len(month_expenses)} transaction{'s' if len(month_expenses) != 1 else ''} this month</div>
              <div class="progress {budget_class}"><span style="width:{budget_pct:.1f}%"></span></div>
              <div class="budget-line"><span>{budget_text}</span><strong>{budget_pct:.0f}%</strong></div>
              <form class="budget-form" method="post" action="budget">
                <input name="budget" type="number" min="0" step="0.01" value="{budget:.2f}" placeholder="Monthly budget" aria-label="Monthly budget" />
                <button type="submit">Set budget</button>
              </form>
            </section>

            <section class="panel">
              <div class="panel-head"><h2>Spending by category</h2></div>
              {breakdown_html}
            </section>

            <section class="panel">
              <div class="panel-head"><h2>Add expense</h2></div>
              <form method="post" action="add">
                <div class="form-grid">
                  <div class="field full">
                    <label>Title</label>
                    <input name="title" required placeholder="e.g. Grocery run" />
                  </div>
                  <div class="field">
                    <label>Amount</label>
                    <input name="amount" type="number" min="0.01" step="0.01" required placeholder="0.00" />
                  </div>
                  <div class="field">
                    <label>Category</label>
                    <select name="category">{category_options}</select>
                  </div>
                  <div class="field">
                    <label>Date</label>
                    <input name="date" type="date" value="{today.isoformat()}" required />
                  </div>
                  <div class="field">
                    <label>Note</label>
                    <input name="note" placeholder="Optional" />
                  </div>
                </div>
                <button class="btn" type="submit">+ Add expense</button>
              </form>
            </section>
          </div>
        </div>
      </main>
    </body>
    </html>
    """
    return HTMLResponse(html)


@app.post("/add")
def add_expense(
    title: str = Form(...),
    amount: float = Form(...),
    category: str = Form("Other"),
    date: str = Form(...),
    note: str = Form(""),
):
    clean_title = title.strip()
    if not clean_title or amount <= 0:
        return RedirectResponse(url="./", status_code=303)
    if category not in CATEGORIES:
        category = "Other"
    try:
        Date.fromisoformat(date)
    except ValueError:
        date = Date.today().isoformat()

    state = load_state()
    state["expenses"].append(
        {
            "id": secrets.token_hex(5),
            "title": clean_title,
            "amount": round(amount, 2),
            "category": category,
            "date": date,
            "note": note.strip(),
        }
    )
    save_state(state)
    return RedirectResponse(url="./", status_code=303)


@app.post("/expenses/{expense_id}/delete")
def delete_expense(expense_id: str):
    state = load_state()
    state["expenses"] = [e for e in state["expenses"] if e.get("id") != expense_id]
    save_state(state)
    return RedirectResponse(url="../../", status_code=303)


@app.post("/budget")
def set_budget(budget: float = Form(...)):
    state = load_state()
    state["budget"] = max(0.0, round(budget, 2))
    save_state(state)
    return RedirectResponse(url="./", status_code=303)


@app.get("/export.csv")
def export_csv():
    state = load_state()
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["Date", "Title", "Category", "Amount", "Note"])
    for item in sorted(state["expenses"], key=lambda e: e.get("date", "")):
        writer.writerow(
            [
                item.get("date", ""),
                item.get("title", ""),
                item.get("category", ""),
                f"{float(item.get('amount', 0)):.2f}",
                item.get("note", ""),
            ]
        )
    return Response(
        content=buffer.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="expenses.csv"'},
    )


@app.get("/health")
def health():
    return {"status": "ok", "module": "expense-tracker"}
