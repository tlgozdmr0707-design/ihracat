"""İnternet gerektirmeyen testler:  python -m pytest tests"""
import os
import sys
import tempfile
from datetime import date

os.environ["LEADS_DB"] = os.path.join(tempfile.mkdtemp(), "t.db")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest

import db
import scraper as s

T = date(2026, 12, 29)


def ev(title, body="", url="https://firma-ornek.com/x", html=None, countries=("Almanya",)):
    page = s.parse_page(html, url) if html else None
    return s.evaluate(dict(title=title, body=body, href=url), page, list(countries), T)


@pytest.mark.parametrize("title,body", [
    ("Looking for supplier of butter cookies", "We are an importer in Germany, private label, 2 containers"),
    ("Buying lead: Biscotti wanted - Germany", "Buyer needs biscotti, contact buyer"),
    ("We import biscuits and confectionery", "Importer from Hamburg, Germany"),
    ("Lieferant gesucht für Gebäck und Kekse", "Großhandel in Deutschland sucht Lieferanten"),
    ("Kurabiye alım talebi", "Almanya toptancı kurabiye ve kuru pasta tedarikçi arıyor"),
    ("Müller Foods - importer and distributor of biscuits", "Wholesale distributor of sweet biscuits in Germany"),
])
def test_accept(title, body):
    lead, why = ev(title, body)
    assert lead, why
    assert 4 <= lead["score"] <= 10


@pytest.mark.parametrize("title,body,url", [
    ("Easy Biscotti Recipe", "Homemade biscotti with almonds", "https://blog.com/a"),
    ("Kurabiye tarifi", "Evde kurabiye nasıl yapılır", "https://blog.com/a"),
    ("Cookie making machine for sale", "biscuit production line, buyers wanted", "https://m.com/a"),
    ("Butter cookies 200g", "Buy butter cookies online", "https://www.amazon.de/dp/1"),
    ("Biscuits Market Size Report 2026", "importers distributors biscuits", "https://r.com/a"),
    ("Leading manufacturer of biscuits and cookies", "We are a manufacturer and exporter of cookies", "https://f.com/a"),
    ("Looking for supplier of steel pipes", "This site uses cookies. Accept all cookies.", "https://p.com/a"),
    ("Importer of food products", "We use cookies to improve your experience", "https://p.com/a"),
    ("Biscotti", "Crunchy italian biscotti", "https://p.com/a"),
])
def test_reject(title, body, url):
    lead, why = ev(title, body, url)
    assert lead is None and why


def test_wrong_country_loses_points():
    good, _ = ev("Looking for supplier of butter cookies in Germany")
    bad, _ = ev("Looking for supplier of butter cookies in India")
    assert bad is None or bad["score"] < good["score"]


def test_distributor_seeker_is_separate_and_capped():
    lead, why = ev("Distributors wanted for our cookies in Germany", "bakery cookies private label")
    assert lead, why
    assert lead["lead_type"] == "Distribütör Arayan" and lead["score"] <= 5


def test_page_extraction():
    html = """<html><head><title>Import</title><meta property="article:published_time" content="2026-12-01">
    <script type="application/ld+json">{"@type":"Organization","name":"Muster GmbH"}</script></head><body>
    <a href="mailto:einkauf@firma-ornek.com?subject=x">Mail</a> logo@2x.png Tel: +49 (0)40 123 456 78</body></html>"""
    lead, why = ev("Looking for supplier biscuits Germany", html=html)
    assert lead, why
    assert (lead["company"], lead["email"], lead["phone"], lead["published"]) == ("Muster GmbH", "einkauf@firma-ornek.com", "+494012345678", "2026-12-01")


def test_old_lead_rejected():
    assert ev("Looking for supplier biscuits", html='<meta property="article:published_time" content="2020-01-01">')[1].startswith("Eski")


def test_ted():
    n = {"publication-number": "1-2026", "notice-title": {"eng": "Germany – Biscuits – Supply", "deu": "x"}, "buyer-name": {"deu": ["Stadt Köln"]}, "buyer-country": ["DEU"],
         "publication-date": "2026-12-20+01:00", "deadline-receipt-tender-date-lot": ["2027-01-20+01:00"], "classification-cpv": ["15820000"]}
    lead, _ = s.parse_ted(n, T)
    assert lead["company"] == "Stadt Köln" and lead["country"] == "Almanya" and lead["score"] == 9
    big = [f"0{i}000000" for i in range(20)]
    assert s.parse_ted(n | {"notice-title": "Food", "classification-cpv": big + ["15812000"]}, T)[0] is None
    assert s.parse_ted(n | {"notice-title": "Food", "classification-cpv": big + ["15820000"]}, T)[0]["score"] == 6
    assert s.parse_ted(n | {"deadline-receipt-tender-date-lot": ["2026-12-01+01:00"]}, T)[0] is None


def test_run_survives_failures(monkeypatch):
    monkeypatch.setattr(s, "find_bulletins", lambda: ([], ["x"]))
    monkeypatch.setattr(s, "search_ted", lambda *a: 1 / 0)
    monkeypatch.setattr(s, "fetch_page", lambda u: None)
    monkeypatch.setattr(s.time, "sleep", lambda x: None)
    monkeypatch.setattr(s, "web_search", lambda q, r: [dict(title="Looking for supplier of cookies and biscuits", body="Germany", href="https://a.de/1?utm_source=x")])
    got = []
    st = s.run_search(["Almanya"], 3, lambda l: got.append(l) or True)
    assert len(got) == 1 and st["new"] == 1 and st["errors"]


def test_db_and_backup_roundtrip():
    db.init()
    assert db.add_lead(dict(url="https://a", title="A", score=5)) and not db.add_lead(dict(url="https://a", title="A"))
    i = db.get_leads()[0]["id"]
    db.update_lead(i, status="Ele", note="not")
    dump = db.export_json()
    db.update_lead(i, status="Yeni", note="")
    assert db.import_json(dump) == 1
    assert db.get_leads()[0]["status"] == "Ele" and db.get_leads()[0]["note"] == "not"
    with pytest.raises(ValueError):
        db.import_json("[]")


def test_backup_never_overwrites_when_restore_failed(monkeypatch):
    calls = []

    def fake(method, url, **kw):
        calls.append(method)
        raise OSError("ağ yok")
    monkeypatch.setattr(db.requests, "request", fake)
    b = db.GitHubBackup("t", "a/b")
    b.restore()
    b._dirty.set()
    b._save()
    assert "PUT" not in calls and b.error


def test_backup_creates_branch_and_saves(monkeypatch):
    log = []

    class R:
        def __init__(self, code, data=None):
            self.status_code, self.data, self.content = code, data, b""

        def json(self):
            return self.data

    def fake(method, url, **kw):
        path = url.split("/repos/a/b")[1]
        log.append((method, path, kw.get("json")))
        if path == "":
            return R(200, {"default_branch": "main"})
        if path == "/git/ref/heads/main":
            return R(200, {"object": {"sha": "abc"}})
        return R(404) if method == "GET" else R(201, {})
    monkeypatch.setattr(db.requests, "request", fake)
    db.init()
    b = db.GitHubBackup("t", "a/b")
    b.restore()
    assert b.ready and not b.error
    b._dirty.set()
    b._save()
    assert not b.error and b.last_ok
    assert ("POST", "/git/refs", {"ref": "refs/heads/veri-yedek", "sha": "abc"}) in log
    put = log[-1]
    assert put[0] == "PUT" and put[2]["branch"] == "veri-yedek" and "sha" not in put[2]


PAGE = """100

Ülke: Birleşik Krallık
Bilgiyi İleten Temsilcilik: Londra Ticaret Müşavirliği
Talep Türü: {kind}
Sektör: Muhtelif
Konu: {subject}
Başlangıç Tarihi: 20.12.2026
Bitiş Tarihi: {end}
Firma/Kurum Adı: Ornek Ltd
İletişim Kişisi: A B
E-Posta Adresi: buy@ornek-ltd.co.uk
İnternet Adresi:
Telefon No: +44 20 7946 0000
Faks No:
Talep Detayı:
Firma tedarikçi aramaktadır.
"""


def bulletin(kind="İthal Talepleri", subject="Bisküvi ve kurabiye", end="31.01.2027", tenders=True):
    recs = s.parse_bulletin(["İÇİNDEKİLER ....... 7", PAGE.format(kind=kind, subject=subject, end=end), "Devam metni"])
    assert len(recs) == 1 and recs[0]["detail"].endswith("Devam metni")
    return s.judge_request(recs[0], "https://x/b.pdf", None, T, tenders)


def test_official_import_request():
    lead, why = bulletin()
    assert lead, why
    assert (lead["lead_type"], lead["country"], lead["email"], lead["phone"]) == (s.OFFICIAL_KIND, "İngiltere", "buy@ornek-ltd.co.uk", "+442079460000")
    assert lead["score"] == 10 and lead["url"] == "https://x/b.pdf#page=2" and lead["deadline"] == "2027-01-31"


def test_official_request_filters():
    assert bulletin(subject="Kablo alımı")[0] is None
    assert bulletin(subject="Bisküvi makinesi, oven")[0] is None
    assert bulletin(end="01.12.2026")[0] is None
    assert bulletin(kind="Mal Alım İhalesi")[0]["lead_type"] == "İhale"
    assert bulletin(kind="Mal Alım İhalesi", tenders=False)[0] is None
    assert bulletin(subject="Gıda ürünleri")[0]["score"] == 5
    assert bulletin(subject="Ambalajlı gıda tedarikçisi arayışı")[0]["score"] == 7
    assert bulletin(subject="Dondurulmuş tavuk, gıda")[0] is None


def test_broken_secrets_lock_the_app(tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest
    (tmp_path / ".streamlit").mkdir()
    (tmp_path / ".streamlit" / "secrets.toml").write_text("APP_PASSWORD = “abc”\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    app = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app.py")
    at = AppTest.from_file(app, default_timeout=30).run()
    assert not at.exception and "Secrets" in at.error[0].value and not at.multiselect
