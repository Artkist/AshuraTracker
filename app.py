import sqlite3
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

DB = Path(__file__).with_name("ashura.db")

app = FastAPI(title="AshuraTracker")


def connect():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    return con


def initialize():
    with connect() as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS series (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL UNIQUE,
                source_url TEXT DEFAULT '',
                added_at TEXT NOT NULL
            )
        """)

        con.execute("""
            CREATE TABLE IF NOT EXISTS chapters (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                series_id INTEGER NOT NULL,
                chapter TEXT NOT NULL,
                url TEXT DEFAULT '',
                released_at TEXT DEFAULT '',
                read INTEGER DEFAULT 0,
                added_at TEXT NOT NULL,
                UNIQUE(series_id, chapter)
            )
        """)


initialize()


class SeriesData(BaseModel):
    title: str
    source_url: str = ""


class ChapterData(BaseModel):
    series_id: int
    chapter: str
    url: str = ""
    released_at: str = ""


@app.get("/api/series")
def get_series():
    with connect() as con:
        rows = con.execute("""
            SELECT s.*,
            (SELECT COUNT(*) FROM chapters c
             WHERE c.series_id=s.id) AS total,
            (SELECT COUNT(*) FROM chapters c
             WHERE c.series_id=s.id AND c.read=0) AS unread
            FROM series s
            ORDER BY s.title COLLATE NOCASE
        """).fetchall()

        return [dict(row) for row in rows]


@app.post("/api/series")
def add_series(data: SeriesData):
    title = data.title.strip()

    if not title:
        raise HTTPException(400, "Title is required")

    try:
        with connect() as con:
            cur = con.execute(
                "INSERT INTO series(title,source_url,added_at) VALUES(?,?,?)",
                (title, data.source_url.strip(),
                 datetime.now().isoformat(timespec="seconds"))
            )

            return {"id": cur.lastrowid, "title": title}

    except sqlite3.IntegrityError:
        raise HTTPException(409, "Series already exists")


@app.delete("/api/series/{series_id}")
def delete_series(series_id: int):
    with connect() as con:
        con.execute(
            "DELETE FROM chapters WHERE series_id=?",
            (series_id,)
        )

        cur = con.execute(
            "DELETE FROM series WHERE id=?",
            (series_id,)
        )

        if cur.rowcount == 0:
            raise HTTPException(404, "Series not found")

    return {"success": True}


@app.get("/api/chapters")
def get_chapters(search: str = "", status: str = "all"):
    sql = """
        SELECT chapters.*, series.title AS series_title
        FROM chapters
        JOIN series ON series.id=chapters.series_id
        WHERE 1=1
    """

    args = []

    if search:
        sql += " AND (series.title LIKE ? OR chapters.chapter LIKE ?)"
        args.extend([f"%{search}%", f"%{search}%"])

    if status == "unread":
        sql += " AND chapters.read=0"

    elif status == "read":
        sql += " AND chapters.read=1"

    sql += " ORDER BY chapters.added_at DESC"

    with connect() as con:
        rows = con.execute(sql, args).fetchall()
        return [dict(row) for row in rows]


@app.post("/api/chapters")
def add_chapter(data: ChapterData):
    chapter = data.chapter.strip()

    if not chapter:
        raise HTTPException(400, "Chapter is required")

    with connect() as con:
        exists = con.execute(
            "SELECT id FROM series WHERE id=?",
            (data.series_id,)
        ).fetchone()

        if not exists:
            raise HTTPException(404, "Series not found")

        try:
            cur = con.execute("""
                INSERT INTO chapters
                (series_id,chapter,url,released_at,added_at)
                VALUES(?,?,?,?,?)
            """, (
                data.series_id,
                chapter,
                data.url.strip(),
                data.released_at.strip(),
                datetime.now().isoformat(timespec="seconds")
            ))

            return {"id": cur.lastrowid}

        except sqlite3.IntegrityError:
            raise HTTPException(409, "Chapter already exists")


@app.patch("/api/chapters/{chapter_id}/read")
def toggle_read(chapter_id: int, read: bool = True):
    with connect() as con:
        cur = con.execute(
            "UPDATE chapters SET read=? WHERE id=?",
            (int(read), chapter_id)
        )

        if cur.rowcount == 0:
            raise HTTPException(404, "Chapter not found")

    return {"success": True}


PAGE = """
<!DOCTYPE html>
<html>
<head>
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>AshuraTracker</title>

<style>
body {
    background: #111;
    color: white;
    font-family: Arial, sans-serif;
    margin: 0;
    padding: 20px;
}
h1 { color: #c59aff; }
section {
    background: #202020;
    padding: 16px;
    border-radius: 12px;
    margin-bottom: 20px;
}
input, select, button {
    padding: 12px;
    margin: 4px;
    border-radius: 8px;
    border: 1px solid #444;
    box-sizing: border-box;
}
input, select {
    background: #333;
    color: white;
}
button {
    background: #c59aff;
    color: black;
    font-weight: bold;
}
.item {
    border-top: 1px solid #444;
    padding: 12px 4px;
}
small { color: #aaa; }
</style>
</head>

<body>

<h1>📚 AshuraTracker</h1>
<p>Your personal chapter tracker</p>

<section>
<h2>Add Series</h2>

<input id="title" placeholder="Series title">
<input id="source" placeholder="Link (optional)">

<button onclick="addSeries()">Add Series</button>

<div id="seriesList"></div>
</section>

<section>
<h2>Log Chapter</h2>

<select id="seriesSelect"></select>

<input id="chapter" placeholder="Chapter number/name">
<input id="chapterUrl" placeholder="Chapter link">
<input id="released" placeholder="Release date">

<button onclick="addChapter()">Save Chapter</button>
</section>

<section>
<h2>Latest Releases</h2>

<input id="search" placeholder="Search..." oninput="loadChapters()">

<select id="status" onchange="loadChapters()">
<option value="all">All chapters</option>
<option value="unread">Unread</option>
<option value="read">Read</option>
</select>

<div id="chapterList"></div>
</section>

<script>

async function api(url, options={}) {
    const response = await fetch(url, {
        headers: {"Content-Type": "application/json"},
        ...options
    });

    const result = await response.json();

    if (!response.ok) {
        throw Error(result.detail || "Something went wrong");
    }

    return result;
}

function escapeHTML(text) {
    return String(text || "").replace(/[&<>"']/g, c => ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#39;"
    }[c]));
}

async function refresh() {
    await loadSeries();
    await loadChapters();
}

async function loadSeries() {
    const series = await api("/api/series");

    document.getElementById("seriesSelect").innerHTML =
        series.map(s =>
            `<option value="${s.id}">${escapeHTML(s.title)}</option>`
        ).join("");

    document.getElementById("seriesList").innerHTML =
        series.map(s => `
            <div class="item">
                <b>${escapeHTML(s.title)}</b>
                <br>
                <small>${s.total} chapters | ${s.unread} unread</small>
                <br>
                ${s.source_url ?
                    `<a href="${escapeHTML(s.source_url)}">Source</a>` : ""}
                <button onclick="removeSeries(${s.id})">Delete</button>
            </div>
        `).join("");
}

async function addSeries() {
    try {
        await api("/api/series", {
            method: "POST",
            body: JSON.stringify({
                title: document.getElementById("title").value,
                source_url: document.getElementById("source").value
            })
        });

        document.getElementById("title").value = "";
        document.getElementById("source").value = "";

        await refresh();

    } catch (e) {
        alert(e.message);
    }
}

async function removeSeries(id) {
    if (!confirm("Delete this series and its chapters?")) return;

    await api("/api/series/" + id, {
        method: "DELETE"
    });

    await refresh();
}

async function addChapter() {
    try {
        await api("/api/chapters", {
            method: "POST",
            body: JSON.stringify({
                series_id: Number(
                    document.getElementById("seriesSelect").value
                ),
                chapter: document.getElementById("chapter").value,
                url: document.getElementById("chapterUrl").value,
                released_at: document.getElementById("released").value
            })
        });

        document.getElementById("chapter").value = "";
        document.getElementById("chapterUrl").value = "";
        document.getElementById("released").value = "";

        await refresh();

    } catch (e) {
        alert(e.message);
    }
}

async function loadChapters() {
    const search = encodeURIComponent(
        document.getElementById("search").value
    );

    const status = document.getElementById("status").value;

    const chapters = await api(
        `/api/chapters?search=${search}&status=${status}`
    );

    document.getElementById("chapterList").innerHTML =
        chapters.map(c => `
            <div class="item">
                <b>${escapeHTML(c.series_title)}</b>
                <br>
                Chapter: ${escapeHTML(c.chapter)}
                <br>
                <small>
                    ${escapeHTML(c.released_at || "Date unknown")}
                    | ${c.read ? "Read" : "Unread"}
                </small>
                <br>
                ${c.url ?
                    `<a href="${escapeHTML(c.url)}">Open chapter</a>` : ""}
                <button onclick="markRead(${c.id},${!c.read})">
                    ${c.read ? "Mark Unread" : "Mark Read"}
                </button>
            </div>
        `).join("");
}

async function markRead(id, read) {
    await api(`/api/chapters/${id}/read?read=${read}`, {
        method: "PATCH"
    });

    await loadChapters();
    await loadSeries();
}

refresh();

</script>
</body>
</html>
"""

@app.get("/", response_class=HTMLResponse)
def home():
    return PAGE