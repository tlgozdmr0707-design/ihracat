"""Veritabanı (SQLite) ve yedekleme.

Streamlit Community Cloud'un diski kalıcı değildir: uygulama yeniden kurulunca
leads.db silinebilir. Bu yüzden iki yedek yolu var:
  1) Ayarlar ekranından elle yedek indirme / geri yükleme
  2) İsteğe bağlı: GitHub deposunda ayrı bir dala otomatik yedek
"""
import base64
import json
import os
import sqlite3
import threading
from datetime import datetime, timezone

import requests

DB_PATH = os.environ.get("LEADS_DB", os.path.join(os.path.dirname(os.path.abspath(__file__)), "leads.db"))
STATUSES = ["Yeni", "İletişime Geçildi", "Numune Gönderildi", "Ele"]
FIELDS = ["url", "title", "company", "country", "product", "source", "lead_type", "email", "phone",
          "published", "deadline", "snippet", "score", "reason", "status", "note", "created_at"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS leads (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    url TEXT UNIQUE NOT NULL,
    title TEXT NOT NULL DEFAULT '', company TEXT NOT NULL DEFAULT '',
    country TEXT NOT NULL DEFAULT '', product TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT '', lead_type TEXT NOT NULL DEFAULT '',
    email TEXT NOT NULL DEFAULT '', phone TEXT NOT NULL DEFAULT '',
    published TEXT NOT NULL DEFAULT '', deadline TEXT NOT NULL DEFAULT '',
    snippet TEXT NOT NULL DEFAULT '', score INTEGER NOT NULL DEFAULT 0,
    reason TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'Yeni',
    note TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS queries (query TEXT PRIMARY KEY, last_run TEXT NOT NULL);
"""


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class _Conn:
    """Her işlemde bağlantı açar, bitince kaydeder ve kapatır."""

    def __enter__(self):
        self.con = sqlite3.connect(DB_PATH, timeout=20)
        self.con.row_factory = sqlite3.Row
        return self.con

    def __exit__(self, exc_type, *_):
        try:
            if exc_type is None:
                self.con.commit()
        finally:
            self.con.close()


def init():
    with _Conn() as con:
        con.executescript(SCHEMA)


# ---------- Talepler ----------
def add_lead(lead):
    """Yeni talebi ekler. Aynı link zaten varsa dokunmaz, False döner."""
    row = {f: "" for f in FIELDS} | {"score": 0, "status": "Yeni", "created_at": now()}
    row |= {k: v for k, v in lead.items() if k in FIELDS and v is not None}
    if row["status"] not in STATUSES:
        row["status"] = "Yeni"
    with _Conn() as con:
        cur = con.execute(
            f"INSERT OR IGNORE INTO leads ({','.join(FIELDS)}) VALUES ({','.join('?' * len(FIELDS))})",
            [row[f] for f in FIELDS])
        return cur.rowcount > 0


def get_leads():
    with _Conn() as con:
        return [dict(r) for r in con.execute("SELECT * FROM leads ORDER BY score DESC, id DESC")]


def known_urls():
    with _Conn() as con:
        return {r[0] for r in con.execute("SELECT url FROM leads")}


def update_lead(lead_id, **values):
    values = {k: v for k, v in values.items() if k in ("status", "note")}
    if values:
        with _Conn() as con:
            con.execute(f"UPDATE leads SET {', '.join(k + '=?' for k in values)} WHERE id=?",
                        [*values.values(), lead_id])


# ---------- Ayarlar ve arama geçmişi ----------
def get_setting(key, default=None):
    with _Conn() as con:
        r = con.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return json.loads(r[0]) if r else default


def set_setting(key, value):
    with _Conn() as con:
        con.execute("INSERT OR REPLACE INTO settings VALUES (?,?)", (key, json.dumps(value, ensure_ascii=False)))


def query_history():
    with _Conn() as con:
        return {r[0]: r[1] for r in con.execute("SELECT query, last_run FROM queries")}


def mark_query(query):
    with _Conn() as con:
        con.execute("INSERT OR REPLACE INTO queries VALUES (?,?)", (query, now()))


# ---------- Yedek ----------
def export_json():
    with _Conn() as con:
        data = {
            "leads": [{f: r[f] for f in FIELDS} for r in con.execute("SELECT * FROM leads")],
            "settings": {r[0]: json.loads(r[1]) for r in con.execute("SELECT * FROM settings")},
            "queries": {r[0]: r[1] for r in con.execute("SELECT * FROM queries")},
        }
    return json.dumps(data, ensure_ascii=False, indent=1)


def import_json(text):
    """Yedeği geri yükler; mevcut kayıtların durum ve notları yedektekiyle güncellenir."""
    data = json.loads(text)
    if not isinstance(data, dict) or not isinstance(data.get("leads"), list):
        raise ValueError("Bu dosya bir yedek dosyası değil.")
    for lead in data["leads"]:
        if not add_lead(lead) and lead.get("status") in STATUSES:
            with _Conn() as con:
                con.execute("UPDATE leads SET status=?, note=? WHERE url=?",
                            (lead["status"], lead.get("note", ""), lead["url"]))
    for k, v in data.get("settings", {}).items():
        set_setting(k, v)
    with _Conn() as con:
        con.executemany("INSERT OR REPLACE INTO queries VALUES (?,?)", list(data.get("queries", {}).items()))
    return len(data["leads"])


class GitHubBackup:
    """Verileri depodaki 'veri-yedek' dalına yazar (uygulamanın dalına dokunmaz)."""
    BRANCH, FILE = "veri-yedek", "yedek.json"

    def __init__(self, token, repo):
        self.repo = repo
        self.api = f"https://api.github.com/repos/{repo}"
        self.headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
        self.ready = False          # Eski yedek okunmadan üstüne ASLA yazılmaz
        self.error = ""
        self.last_ok = ""
        self._lock = threading.Lock()
        self._dirty = threading.Event()

    def _req(self, method, path, ok=(200, 201), **kw):
        headers = self.headers | kw.pop("headers", {})
        r = requests.request(method, self.api + path, headers=headers, timeout=20, **kw)
        if r.status_code not in ok:
            raise RuntimeError(f"GitHub yanıtı {r.status_code} ({path})")
        return r

    def restore(self):
        try:
            self._req("GET", "")  # anahtar/depo adı yanlışsa burada anlaşılır
            r = self._req("GET", f"/contents/{self.FILE}", ok=(200, 404), params={"ref": self.BRANCH},
                          headers={"Accept": "application/vnd.github.raw+json"})
            if r.status_code == 200:
                import_json(r.content.decode("utf-8"))
            self.ready, self.error = True, ""
        except Exception as e:
            self.error = f"Yedek okunamadı: {e}"

    def save_async(self):
        self._dirty.set()
        threading.Thread(target=self._save, daemon=True).start()

    def _save(self):
        with self._lock:
            if not self._dirty.is_set():
                return  # bekleyen değişikliği önceki iş zaten kaydetti
            if not self.ready:
                self.restore()
                if not self.ready:
                    return
            self._dirty.clear()
            try:
                if self._req("GET", f"/git/ref/heads/{self.BRANCH}", ok=(200, 404)).status_code == 404:
                    main = self._req("GET", "").json()["default_branch"]
                    sha = self._req("GET", f"/git/ref/heads/{main}").json()["object"]["sha"]
                    self._req("POST", "/git/refs", json={"ref": f"refs/heads/{self.BRANCH}", "sha": sha})
                old = self._req("GET", f"/contents/{self.FILE}", ok=(200, 404), params={"ref": self.BRANCH})
                body = {"message": "Otomatik veri yedegi", "branch": self.BRANCH,
                        "content": base64.b64encode(export_json().encode()).decode()}
                if old.status_code == 200:
                    body["sha"] = old.json()["sha"]
                self._req("PUT", f"/contents/{self.FILE}", json=body)
                self.error, self.last_ok = "", now()
            except Exception as e:
                self._dirty.set()
                self.error = f"Yedek yazılamadı: {e}"
