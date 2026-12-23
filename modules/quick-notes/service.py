import json
import os
import secrets
import textwrap
import unicodedata
from datetime import datetime
from html import escape
from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

app = FastAPI()

DATA_DIR = Path(os.getenv("STACKBOX_DATA_DIR", Path(__file__).resolve().parent / "data"))
DATA_FILE = DATA_DIR / "state.json"

COLORS = {
    "cyan": "#22d3ee",
    "violet": "#a78bfa",
    "amber": "#fbbf24",
    "rose": "#fb7185",
    "emerald": "#34d399",
    "slate": "#94a3b8",
}


def load_notes() -> list[dict]:
    if DATA_FILE.exists():
        try:
            data = json.loads(DATA_FILE.read_text())
            if isinstance(data, list):
                return data
        except Exception:
            pass
    now = datetime.now().isoformat(timespec="seconds")
    seed = [
        {
            "id": "welcome",
            "title": "Welcome to PDF Notes",
            "body": (
                "This is your notes workspace.\n\n"
                "Write anything here: meeting notes, ideas, study summaries, or checklists. "
                "Format with plain text paragraphs, organize with tags, pin important notes, "
                "choose an accent color, and export any note as a PDF.\n\n"
                "Try the search box, tag filters, and the Export PDF button."
            ),
            "tags": ["welcome", "guide"],
            "color": "cyan",
            "pinned": True,
            "created_at": now,
            "updated_at": now,
        }
    ]
    save_notes(seed)
    return seed


def save_notes(notes: list[dict]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp = DATA_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(notes, indent=2))
    os.replace(tmp, DATA_FILE)


def parse_tags(raw: str) -> list[str]:
    tags: list[str] = []
    for piece in raw.replace("#", ",").split(","):
        tag = piece.strip().lower()
        if tag and tag not in tags:
            tags.append(tag)
    return tags[:8]


def pretty_time(value: str) -> str:
    try:
        return datetime.fromisoformat(value).strftime("%b %d, %Y · %H:%M")
    except Exception:
        return value


def preview_text(body: str) -> str:
    return str(body or "").replace("\n", " ")[:96] or "Empty note"


def pdf_escape(value: str) -> str:
    text = unicodedata.normalize("NFKD", str(value)).encode("ascii", "replace").decode("ascii")
    text = text.replace("\r", " ").replace("\n", " ")
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def wrap_block(text: str, width: int) -> list[str]:
    lines: list[str] = []
    for paragraph in str(text).splitlines():
        if not paragraph.strip():
            lines.append("")
            continue
        wrapped = textwrap.wrap(paragraph, width=width, break_long_words=True, break_on_hyphens=False)
        lines.extend(wrapped or [""])
    return lines


def build_pdf(blocks: list[tuple[str, str]]) -> bytes:
    """Create a simple multi-page PDF from (style, text) blocks."""
    page_width, page_height, margin = 595, 842, 56
    bottom = 58
    styles = {
        "title": (22, "F2", 30, 0.56),
        "h2": (15, "F2", 23, 0.56),
        "meta": (9, "F1", 14, 0.5),
        "body": (11, "F1", 16, 0.52),
        "space": (8, "F1", 10, 0.5),
    }

    pages: list[list[str]] = [[]]
    y = page_height - margin

    def new_page() -> None:
        nonlocal y
        pages.append([])
        y = page_height - margin

    for style, text in blocks:
        size, font, leading, factor = styles[style]
        if style == "space":
            y -= 10
            continue
        max_chars = max(10, int((page_width - margin * 2) / (size * factor)))
        lines = wrap_block(text, max_chars)
        for line in lines:
            if y - leading < bottom:
                new_page()
            if line:
                pages[-1].append(
                    f"BT /{font} {size} Tf 1 0 0 1 {margin} {y:.1f} Tm ({pdf_escape(line)}) Tj ET"
                )
            y -= leading

    total = len(pages)
    for index, ops in enumerate(pages, start=1):
        ops.append(
            f"BT /F1 8 Tf 1 0 0 1 {margin} 30 Tm (StackBox Quick Notes - Page {index} of {total}) Tj ET"
        )

    objects: dict[int, bytes] = {
        1: b"<< /Type /Catalog /Pages 2 0 R >>",
        3: b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        4: b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>",
    }
    next_id = 5
    page_ids: list[int] = []
    for ops in pages:
        page_id = next_id
        content_id = next_id + 1
        next_id += 2
        page_ids.append(page_id)
        stream = "\n".join(ops).encode("ascii")
        objects[page_id] = (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {page_width} {page_height}] "
            f"/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents {content_id} 0 R >>"
        ).encode("ascii")
        objects[content_id] = (
            f"<< /Length {len(stream)} >>\nstream\n".encode("ascii")
            + stream
            + b"\nendstream"
        )

    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects[2] = f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode("ascii")

    max_id = max(objects)
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0] * (max_id + 1)
    for obj_id in range(1, max_id + 1):
        offsets[obj_id] = len(out)
        out += f"{obj_id} 0 obj\n".encode("ascii")
        out += objects[obj_id]
        out += b"\nendobj\n"

    xref_pos = len(out)
    out += f"xref\n0 {max_id + 1}\n".encode("ascii")
    out += b"0000000000 65535 f \n"
    for obj_id in range(1, max_id + 1):
        out += f"{offsets[obj_id]:010d} 00000 n \n".encode("ascii")
    out += (
        f"trailer\n<< /Size {max_id + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n"
    ).encode("ascii")
    return bytes(out)


def note_blocks(note: dict) -> list[tuple[str, str]]:
    tags = ", ".join(note.get("tags", [])) or "untagged"
    return [
        ("title", note.get("title") or "Untitled note"),
        ("meta", f"Updated {pretty_time(note.get('updated_at', ''))} | Tags: {tags}"),
        ("space", ""),
        ("body", note.get("body") or ""),
    ]


@app.get("/", response_class=HTMLResponse)
def home(request: Request, note: str = "", q: str = "", tag: str = "", new: str = ""):
    notes = load_notes()
    query = q.strip()
    active_tag = tag.strip().lower()

    sorted_notes = sorted(
        notes,
        key=lambda n: (bool(n.get("pinned")), n.get("updated_at", "")),
        reverse=True,
    )
    filtered = []
    for item in sorted_notes:
        if active_tag and active_tag not in [t.lower() for t in item.get("tags", [])]:
            continue
        haystack = " ".join(
            [str(item.get("title", "")), str(item.get("body", "")), " ".join(item.get("tags", []))]
        ).lower()
        if query.lower() not in haystack:
            continue
        filtered.append(item)

    all_tags: list[str] = []
    for item in sorted_notes:
        for t in item.get("tags", []):
            if t not in all_tags:
                all_tags.append(t)
    all_tags = all_tags[:12]

    selected = next((n for n in notes if n.get("id") == note), None)
    creating = new == "1" or (selected is None and not notes)
    if not creating and selected is None and filtered:
        selected = filtered[0]

    note_cards = "".join(
        f"""
        <a class="note-card {'active' if selected and selected.get('id') == item.get('id') and not creating else ''}"
           style="--accent:{COLORS.get(item.get('color', 'cyan'), COLORS['cyan'])}"
           href="./?note={quote(str(item.get('id', '')))}">
          <div class="note-card-top">
            <strong>{escape(str(item.get('title') or 'Untitled note'))}</strong>
            {'<span class="pin">★</span>' if item.get('pinned') else ''}
          </div>
          <p>{escape(preview_text(str(item.get('body') or '')))}</p>
          <div class="note-card-meta">
            <span>{escape(pretty_time(str(item.get('updated_at', ''))))}</span>
            <div class="mini-tags">{''.join(f'<i>{escape(t)}</i>' for t in item.get('tags', [])[:3])}</div>
          </div>
        </a>
        """
        for item in filtered
    ) or '<div class="side-empty">No notes match your search.</div>'

    tag_chips = f'<a class="tag-chip {"active" if not active_tag else ""}" href="./?q={quote(query)}">All</a>'
    for t in all_tags:
        active = "active" if t.lower() == active_tag else ""
        tag_chips += (
            f'<a class="tag-chip {active}" href="./?tag={quote(t)}&q={quote(query)}">{escape(t)}</a>'
        )

    color_radios = "".join(
        f"""
        <label class="color-pick" style="--swatch:{hex_value}">
          <input type="radio" name="color" value="{key}" {'checked' if key == (selected.get('color', 'cyan') if selected else 'cyan') else ''} />
          <span></span>{key}
        </label>
        """
        for key, hex_value in COLORS.items()
    )

    if creating or selected is None:
        editor_title = "New note"
        editor_meta = "Write something worth keeping."
        editor_form = f"""
          <form class="editor-form" method="post" action="notes/new">
            <input class="title-input" name="title" required placeholder="Note title" />
            <div class="editor-row">
              <div class="field grow">
                <label>Tags</label>
                <input name="tags" placeholder="ideas, work, personal (comma separated)" />
              </div>
            </div>
            <div class="field">
              <label>Accent color</label>
              <div class="color-row">{color_radios}</div>
            </div>
            <div class="field grow">
              <label>Note</label>
              <textarea name="body" rows="15" placeholder="Start writing..."></textarea>
            </div>
            <button class="primary-btn" type="submit">Create note</button>
          </form>
        """
    else:
        note_id = quote(str(selected.get("id", "")))
        tags_value = ", ".join(selected.get("tags", []))
        editor_title = selected.get("title") or "Untitled note"
        editor_meta = f"Created {pretty_time(selected.get('created_at', ''))} · Updated {pretty_time(selected.get('updated_at', ''))}"
        editor_form = f"""
          <div class="editor-toolbar">
            <a class="ghost-btn" href="notes/{note_id}/pdf">Export PDF</a>
            <form method="post" action="notes/{note_id}/pin">
              <button class="ghost-btn" type="submit">{'Unpin' if selected.get('pinned') else 'Pin note'}</button>
            </form>
            <form method="post" action="notes/{note_id}/delete" onsubmit="return confirm('Delete this note?')">
              <button class="ghost-btn danger" type="submit">Delete</button>
            </form>
          </div>
          <form class="editor-form" method="post" action="notes/{note_id}/update">
            <input class="title-input" name="title" value="{escape(str(selected.get('title', '')))}" required placeholder="Note title" />
            <div class="field">
              <label>Tags</label>
              <input name="tags" value="{escape(tags_value)}" placeholder="ideas, work, personal" />
            </div>
            <div class="field">
              <label>Accent color</label>
              <div class="color-row">{color_radios}</div>
            </div>
            <div class="field grow">
              <label>Note</label>
              <textarea name="body" rows="15" placeholder="Start writing...">{escape(str(selected.get('body', '')))}</textarea>
            </div>
            <button class="primary-btn" type="submit">Save changes</button>
          </form>
        """

    accent = COLORS.get(selected.get("color", "cyan") if selected else "cyan", COLORS["cyan"])
    html = f"""
    <!DOCTYPE html>
    <html lang="en">
    <head>
      <meta charset="utf-8">
      <meta name="viewport" content="width=device-width, initial-scale=1.0">
      <link rel="icon" href="/favicon.ico" type="image/svg+xml">
      <title>Quick Notes | StackBox</title>
      <style>
        * {{ box-sizing: border-box; }}
        :root {{ color-scheme: dark; }}
        body {{ margin: 0; min-height: 100vh; font-family: Inter, ui-sans-serif, system-ui, sans-serif; background: radial-gradient(1000px 500px at 80% -10%, rgba(167,139,250,.12), transparent 60%), #07111f; color: #e5eef7; }}
        header {{ height: 68px; display: flex; align-items: center; justify-content: space-between; padding: 0 26px; border-bottom: 1px solid rgba(255,255,255,.08); background: rgba(9,21,36,.86); backdrop-filter: blur(12px); position: sticky; top: 0; z-index: 10; }}
        .brand {{ display: flex; align-items: center; gap: 10px; font-weight: 800; }}
        .brand-mark {{ width: 32px; height: 32px; border-radius: 10px; display: grid; place-items: center; background: linear-gradient(135deg, #a78bfa, #22d3ee); color: #07111f; font-size: 13px; }}
        header a.back {{ color: #67e8f9; text-decoration: none; font-weight: 700; font-size: 13px; }}
        main {{ max-width: 1200px; margin: 0 auto; padding: 28px 20px 56px; }}
        .topbar {{ display: flex; flex-wrap: wrap; align-items: flex-end; justify-content: space-between; gap: 14px; margin-bottom: 20px; }}
        .topbar h1 {{ margin: 0; font-size: clamp(26px, 4vw, 34px); letter-spacing: -.02em; }}
        .topbar p {{ margin: 7px 0 0; color: #8aa0b8; font-size: 14px; }}
        .top-actions {{ display: flex; gap: 8px; flex-wrap: wrap; }}
        .ghost-btn {{ display: inline-flex; align-items: center; justify-content: center; border: 1px solid rgba(255,255,255,.12); border-radius: 10px; background: rgba(255,255,255,.035); color: #d7e4f2; padding: 9px 13px; font: inherit; font-size: 12px; font-weight: 750; cursor: pointer; text-decoration: none; }}
        .ghost-btn:hover {{ border-color: rgba(34,211,238,.45); color: #67e8f9; }}
        .ghost-btn.danger {{ color: #fda4af; border-color: rgba(251,113,133,.25); }}
        .ghost-btn.danger:hover {{ background: rgba(251,113,133,.12); color: #fb7185; border-color: rgba(251,113,133,.5); }}
        .workspace {{ display: grid; grid-template-columns: 330px minmax(0, 1fr); gap: 18px; align-items: start; }}
        .sidebar {{ border: 1px solid rgba(255,255,255,.08); border-radius: 20px; background: rgba(11,23,36,.92); padding: 16px; position: sticky; top: 88px; }}
        .search-box {{ display: flex; gap: 8px; }}
        input, textarea, select {{ width: 100%; border: 1px solid rgba(255,255,255,.1); border-radius: 12px; background: #07111f; color: #e5eef7; padding: 12px 14px; font: inherit; font-size: 14px; outline: none; transition: border-color .15s, box-shadow .15s; }}
        input:focus, textarea:focus {{ border-color: #22d3ee; box-shadow: 0 0 0 3px rgba(34,211,238,.12); }}
        input::placeholder, textarea::placeholder {{ color: #5d7188; }}
        .search-box input {{ padding: 10px 12px; font-size: 13px; }}
        .tag-filters {{ display: flex; flex-wrap: wrap; gap: 6px; margin: 12px 0 14px; }}
        .tag-chip {{ font-size: 11px; font-weight: 750; color: #9fb3c8; text-decoration: none; border: 1px solid rgba(255,255,255,.09); background: rgba(255,255,255,.025); padding: 5px 9px; border-radius: 999px; }}
        .tag-chip:hover {{ color: #fff; }}
        .tag-chip.active {{ background: #22d3ee; color: #07111f; border-color: #22d3ee; }}
        .list-head {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 9px; color: #7f95ad; font-size: 11px; font-weight: 800; letter-spacing: .08em; text-transform: uppercase; }}
        .note-list {{ display: grid; gap: 8px; max-height: 62vh; overflow-y: auto; padding-right: 2px; }}
        .note-card {{ display: block; text-decoration: none; color: inherit; border: 1px solid rgba(255,255,255,.075); border-left: 3px solid var(--accent); border-radius: 13px; padding: 12px; background: rgba(255,255,255,.022); transition: border-color .15s, background .15s, transform .15s; }}
        .note-card:hover {{ background: rgba(255,255,255,.045); transform: translateY(-1px); }}
        .note-card.active {{ background: rgba(34,211,238,.09); border-color: rgba(34,211,238,.35); border-left-color: var(--accent); }}
        .note-card-top {{ display: flex; justify-content: space-between; gap: 8px; align-items: center; }}
        .note-card-top strong {{ font-size: 13px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }}
        .pin {{ color: #fbbf24; font-size: 12px; }}
        .note-card p {{ margin: 6px 0 9px; color: #8aa0b8; font-size: 12px; line-height: 1.45; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }}
        .note-card-meta {{ display: flex; justify-content: space-between; align-items: center; gap: 6px; color: #667c94; font-size: 10px; }}
        .mini-tags {{ display: flex; gap: 4px; flex-wrap: wrap; }}
        .mini-tags i {{ font-style: normal; color: #a5b4fc; background: rgba(99,102,241,.12); padding: 2px 6px; border-radius: 999px; }}
        .side-empty {{ padding: 26px 10px; text-align: center; color: #7f95ad; font-size: 13px; }}
        .editor {{ border: 1px solid rgba(255,255,255,.08); border-top: 3px solid var(--accent); border-radius: 20px; background: linear-gradient(180deg, rgba(15,31,52,.95), rgba(10,23,39,.95)); padding: 22px; min-height: 540px; box-shadow: 0 18px 45px rgba(0,0,0,.22); }}
        .editor-head {{ margin-bottom: 16px; }}
        .editor-head h2 {{ margin: 0 0 6px; font-size: 20px; }}
        .editor-head p {{ margin: 0; color: #7f95ad; font-size: 12px; }}
        .editor-toolbar {{ display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 16px; }}
        .editor-form {{ display: flex; flex-direction: column; gap: 14px; }}
        .title-input {{ font-size: 22px; font-weight: 800; letter-spacing: -.02em; padding: 13px 15px; background: rgba(7,17,31,.65); }}
        .field {{ display: flex; flex-direction: column; gap: 6px; }}
        .field.grow {{ flex: 1; }}
        .field label {{ font-size: 11px; font-weight: 800; letter-spacing: .08em; text-transform: uppercase; color: #8aa0b8; }}
        textarea {{ resize: vertical; min-height: 330px; line-height: 1.65; background: rgba(7,17,31,.65); }}
        .color-row {{ display: flex; flex-wrap: wrap; gap: 8px; }}
        .color-pick {{ display: inline-flex; align-items: center; gap: 6px; border: 1px solid rgba(255,255,255,.09); border-radius: 999px; padding: 6px 10px 6px 7px; font-size: 11px; color: #9fb3c8; cursor: pointer; background: rgba(255,255,255,.02); }}
        .color-pick input {{ display: none; }}
        .color-pick span {{ width: 15px; height: 15px; border-radius: 999px; background: var(--swatch); display: inline-block; }}
        .color-pick:has(input:checked) {{ border-color: var(--swatch); color: #fff; background: color-mix(in srgb, var(--swatch) 14%, transparent); }}
        .primary-btn {{ align-self: flex-start; border: 0; border-radius: 12px; background: linear-gradient(135deg, #22d3ee, #38bdf8); color: #07111f; font: inherit; font-weight: 850; font-size: 14px; padding: 12px 22px; cursor: pointer; transition: transform .15s, filter .15s; }}
        .primary-btn:hover {{ transform: translateY(-1px); filter: brightness(1.06); }}
        @media (max-width: 860px) {{ .workspace {{ grid-template-columns: 1fr; }} .sidebar {{ position: static; }} .note-list {{ max-height: 260px; }} }}
        @media (max-width: 560px) {{ header {{ padding: 0 16px; }} main {{ padding: 20px 12px 44px; }} .editor {{ padding: 16px; }} }}
      </style>
    </head>
    <body>
      <header>
        <div class="brand"><span class="brand-mark" aria-hidden="true"><svg viewBox="0 0 48 48" width="20" height="20" fill="none" stroke="currentColor" stroke-linejoin="round" stroke-width="4"><path d="M8 15 24 6l16 9v18l-16 9-16-9zM8 15l16 9 16-9M24 24v18"/></svg></span>StackBox</div>
        <a class="back" href="/">← Back to workspace</a>
      </header>
      <main>
        <div class="topbar">
          <div>
            <h1>Quick Notes</h1>
            <p>Write, organize, and export your notes as clean PDFs.</p>
          </div>
          <div class="top-actions">
            <a class="ghost-btn" href="export.pdf">Export all as PDF</a>
            <a class="ghost-btn" href="./?new=1">+ New note</a>
          </div>
        </div>
        <div class="workspace">
          <aside class="sidebar">
            <form class="search-box" method="get" action="./">
              <input name="q" value="{escape(query)}" placeholder="Search notes..." />
              {f'<input type="hidden" name="tag" value="{escape(active_tag)}" />' if active_tag else ''}
              <button class="ghost-btn" type="submit">Find</button>
            </form>
            <div class="tag-filters">{tag_chips}</div>
            <div class="list-head"><span>Notes</span><span>{len(filtered)}</span></div>
            <div class="note-list">{note_cards}</div>
          </aside>
          <section class="editor" style="--accent:{accent}">
            <div class="editor-head">
              <h2>{escape(editor_title)}</h2>
              <p>{escape(editor_meta)}</p>
            </div>
            {editor_form}
          </section>
        </div>
      </main>
    </body>
    </html>
    """
    return HTMLResponse(html)


@app.post("/notes/new")
def create_note(
    title: str = Form(...),
    body: str = Form(""),
    tags: str = Form(""),
    color: str = Form("cyan"),
):
    notes = load_notes()
    now = datetime.now().isoformat(timespec="seconds")
    note_id = secrets.token_hex(5)
    notes.append(
        {
            "id": note_id,
            "title": title.strip() or "Untitled note",
            "body": body,
            "tags": parse_tags(tags),
            "color": color if color in COLORS else "cyan",
            "pinned": False,
            "created_at": now,
            "updated_at": now,
        }
    )
    save_notes(notes)
    return RedirectResponse(url=f"../?note={quote(note_id)}", status_code=303)


@app.post("/notes/{note_id}/update")
def update_note(
    note_id: str,
    title: str = Form(...),
    body: str = Form(""),
    tags: str = Form(""),
    color: str = Form("cyan"),
):
    notes = load_notes()
    for item in notes:
        if item.get("id") == note_id:
            item["title"] = title.strip() or "Untitled note"
            item["body"] = body
            item["tags"] = parse_tags(tags)
            item["color"] = color if color in COLORS else item.get("color", "cyan")
            item["updated_at"] = datetime.now().isoformat(timespec="seconds")
            break
    save_notes(notes)
    return RedirectResponse(url=f"../../?note={quote(note_id)}", status_code=303)


@app.post("/notes/{note_id}/delete")
def delete_note(note_id: str):
    notes = [n for n in load_notes() if n.get("id") != note_id]
    save_notes(notes)
    return RedirectResponse(url="../../", status_code=303)


@app.post("/notes/{note_id}/pin")
def toggle_pin(note_id: str):
    notes = load_notes()
    for item in notes:
        if item.get("id") == note_id:
            item["pinned"] = not bool(item.get("pinned"))
            break
    save_notes(notes)
    return RedirectResponse(url=f"../../?note={quote(note_id)}", status_code=303)


@app.get("/notes/{note_id}/pdf")
def note_pdf(note_id: str):
    notes = load_notes()
    note = next((n for n in notes if n.get("id") == note_id), None)
    if not note:
        return Response(content="Note not found", status_code=404)
    pdf = build_pdf(note_blocks(note))
    filename = f"note-{note_id}.pdf"
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get("/export.pdf")
def export_all_pdf():
    notes = sorted(
        load_notes(),
        key=lambda n: (bool(n.get("pinned")), n.get("updated_at", "")),
        reverse=True,
    )
    blocks: list[tuple[str, str]] = [("title", "All Notes"), ("space", "")]
    if not notes:
        blocks.append(("body", "No notes yet."))
    for index, note in enumerate(notes):
        if index:
            blocks.append(("space", ""))
            blocks.append(("space", ""))
        blocks.append(("h2", note.get("title") or "Untitled note"))
        tags = ", ".join(note.get("tags", [])) or "untagged"
        blocks.append(("meta", f"Updated {pretty_time(note.get('updated_at', ''))} | Tags: {tags}"))
        blocks.append(("space", ""))
        blocks.append(("body", note.get("body") or ""))
    pdf = build_pdf(blocks)
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="all-notes.pdf"'},
    )


@app.get("/health")
def health():
    return {"status": "ok", "module": "quick-notes"}
