"""İhracat Radarı: mobil uyumlu arayüz."""
import hmac
import io
import os
import re
import threading
from datetime import date, datetime, timedelta, timezone
from urllib.parse import quote

import pandas as pd
import streamlit as st

import db
import scraper

st.set_page_config(page_title="İhracat Radarı", page_icon="🍪", layout="centered", initial_sidebar_state="collapsed")
st.markdown("""<style>
.block-container{max-width:560px;padding:3.2rem .9rem 5rem}
#MainMenu,footer{visibility:hidden}
.stButton button,.stDownloadButton button,.stLinkButton a,.stFormSubmitButton button{min-height:50px;font-size:17px;font-weight:600;border-radius:12px}
input,textarea,div[data-baseweb="select"]{font-size:16px!important}
div[data-testid="stButtonGroup"] button{min-height:46px;font-size:16px}
h1{font-size:1.7rem!important;padding-bottom:.2rem!important}
h3{font-size:1.12rem!important;line-height:1.35!important;overflow-wrap:anywhere}
[data-testid="stMarkdownContainer"] p{overflow-wrap:anywhere}
</style>""", unsafe_allow_html=True)


def secret(name, default=""):
    try:
        return str(st.secrets.get(name, default)).strip()
    except Exception:  # secrets dosyası hiç yoksa
        return default


# ---------- Şifre (isteğe bağlı) ----------
try:
    len(st.secrets)
except Exception:
    # Secrets yazılmış ama okunamıyorsa uygulama şifresiz AÇILMAMALI
    if any(os.path.exists(os.path.join(d, ".streamlit", "secrets.toml")) for d in (os.path.expanduser("~"), os.getcwd(), os.path.dirname(os.path.abspath(__file__)))):
        st.title("🍪 İhracat Radarı")
        st.error("Secrets bölümü hatalı yazılmış, bu yüzden uygulama kilitli.")
        st.markdown("Streamlit'te **Settings → Secrets** bölümünü açın ve şunları kontrol edin:\n"
                    "- Tırnaklar düz olmalı: `\"` (iPhone'un yazdığı `“ ”` çalışmaz)\n- Her ayar ayrı satırda olmalı\n\nDoğru örnek:")
        st.code('APP_PASSWORD = "sifreniz"', language="toml")
        st.stop()
if secret("APP_PASSWORD") and not st.session_state.get("ok"):
    st.title("🍪 İhracat Radarı")
    with st.form("giris"):
        pw = st.text_input("Şifre", type="password")
        if st.form_submit_button("Giriş", type="primary", width="stretch"):
            if hmac.compare_digest(pw.encode(), secret("APP_PASSWORD").encode()):
                st.session_state.ok = True
                st.rerun()
            st.error("Şifre yanlış.")
    st.stop()


# ---------- Başlangıç ----------
@st.cache_resource
def start():
    db.init()
    backup = None
    if secret("GITHUB_TOKEN") and secret("GITHUB_REPO"):
        backup = db.GitHubBackup(secret("GITHUB_TOKEN"), secret("GITHUB_REPO"))
        backup.restore()
    job = dict(running=False, pct=0.0, msg="", result=None, lock=threading.Lock())
    return backup, job


backup, job = start()
db.init()  # veritabanı dosyası çalışırken silinirse yeniden kur


def changed():
    if backup:
        backup.save_async()


def launch(countries, count, ai, tenders=True):
    """Aramayı arka planda başlatır; telefon kilitlense de arama devam eder."""
    with job["lock"]:
        if job["running"]:
            return
        job.update(running=True, pct=0.0, msg="Başlıyor…", result=None)
    db.set_setting("last_search", dict(countries=countries, count=count, tenders=tenders, at=db.now()))

    def progress(p, m):
        job.update(pct=min(p, 1.0), msg=m)

    def work():
        try:
            job["result"] = scraper.run_search(countries, count, db.add_lead, db.known_urls(), db.query_history(), db.mark_query, progress, ai, tenders)
        except Exception as e:
            job["result"] = dict(new=0, scanned=0, rejected={}, samples=[], ai_used=0, errors=[f"Beklenmeyen hata: {e}"])
        finally:
            job["running"] = False
            changed()
    threading.Thread(target=work, daemon=True).start()


def ai_config():
    for name, key in (("Gemini", "GEMINI_API_KEY"), ("Groq", "GROQ_API_KEY")):
        if secret(key):
            return name, secret(key)
    if st.session_state.get("ai_key_saved"):
        return st.session_state.ai_provider_saved, st.session_state.ai_key_saved
    return None


# ---------- Mesaj taslakları ----------
LANGS = {"İngilizce": "en", "Almanca": "de", "Fransızca": "fr", "İtalyanca": "it", "Hollandaca": "nl", "Arapça": "ar", "Türkçe": "tr"}
DEFAULT_LANG = {"Almanya": "de", "Avusturya": "de", "Fransa": "fr", "İtalya": "it", "Hollanda": "nl"}
ITEMS = {
    "en": "cookies, dry pastries, crispy twice-baked rusks (Selanik gevreği) and biscotti", "de": "Kekse, Trockengebäck, knusprigen Zwieback (Selanik gevreği) und Biscotti",
    "fr": "biscuits, petits gâteaux secs, biscottes croustillantes (Selanik gevreği) et biscotti", "it": "biscotti, pasticceria secca, fette croccanti (Selanik gevreği) e cantucci",
    "nl": "koekjes, droog gebak, knapperige beschuit (Selanik gevreği) en biscotti", "ar": "الكوكيز والمعجنات الجافة والبقسماط المقرمش (Selanik gevreği) والبسكوتي", "tr": "kurabiye, kuru pasta, Selanik gevreği ve biscotti",
}
TEXTS = {
    "en": ("Cookies and biscotti from Türkiye – {brand}", "Hello{to},\n\nI came across your {ref} and would like to introduce {brand}. We produce {items} in Türkiye for export.\n\nWe would be glad to send you our product list, prices and samples. Which products and quantities are you interested in?\n\nBest regards,\n{sign}"),
    "de": ("Kekse und Biscotti aus der Türkei – {brand}", "Guten Tag{to},\n\nich bin auf Ihre {ref} aufmerksam geworden und möchte Ihnen {brand} vorstellen. Wir produzieren in der Türkei {items} für den Export.\n\nGerne senden wir Ihnen Produktliste, Preise und Muster. Für welche Produkte und Mengen interessieren Sie sich?\n\nMit freundlichen Grüßen\n{sign}"),
    "fr": ("Biscuits et biscotti de Turquie – {brand}", "Bonjour{to},\n\nJ'ai pris connaissance de votre {ref} et souhaite vous présenter {brand}. Nous produisons en Turquie des {items} destinés à l'export.\n\nNous serions heureux de vous envoyer notre liste de produits, nos prix et des échantillons. Quels produits et quelles quantités vous intéressent ?\n\nCordialement,\n{sign}"),
    "it": ("Biscotti e cantucci dalla Turchia – {brand}", "Buongiorno{to},\n\nho visto la vostra {ref} e vorrei presentarvi {brand}. Produciamo in Turchia {items} per l'esportazione.\n\nSaremo lieti di inviarvi catalogo, prezzi e campioni. Quali prodotti e quantità vi interessano?\n\nCordiali saluti,\n{sign}"),
    "nl": ("Koekjes en biscotti uit Turkije – {brand}", "Goedendag{to},\n\nIk zag uw {ref} en stel u graag {brand} voor. Wij produceren in Turkije {items} voor de export.\n\nGraag sturen wij u onze productlijst, prijzen en monsters. In welke producten en hoeveelheden bent u geïnteresseerd?\n\nMet vriendelijke groet,\n{sign}"),
    "ar": ("كوكيز وبسكوتي من تركيا – {brand}", "مرحباً{to}،\n\nاطلعنا على {ref} ونود أن نقدم لكم {brand}. ننتج في تركيا {items} للتصدير.\n\nيسعدنا إرسال قائمة المنتجات والأسعار والعينات. ما هي المنتجات والكميات التي تهمكم؟\n\nمع أطيب التحيات،\n{sign}"),
    "tr": ("Türkiye'den kurabiye ve biscotti – {brand}", "Merhaba{to},\n\n{ref} dikkatimizi çekti; size {brand} markasını tanıtmak isteriz. Türkiye'de ihracata yönelik {items} üretiyoruz.\n\nÜrün listemizi, fiyatlarımızı ve numunelerimizi göndermekten memnuniyet duyarız. Hangi ürün ve miktarlarla ilgileniyorsunuz?\n\nSaygılarımla,\n{sign}"),
}
REFS = {  # (talep/ihale, firma)
    "en": ("purchase request", "company"), "de": ("Anfrage", "Firma"), "fr": ("demande d'achat", "entreprise"), "it": ("richiesta d'acquisto", "azienda"),
    "nl": ("inkoopaanvraag", "bedrijf"), "ar": ("طلب الشراء الخاص بكم", "شركتكم"), "tr": ("Alım talebiniz", "Firmanız"),
}


def draft(lead, lang):
    me = db.get_setting("profile", {})
    brand = me.get("brand") or "[MARKA ADINIZ]"
    sign = "\n".join(x for x in (me.get("person") or "[ADINIZ]", brand, me.get("phone"), me.get("email"), me.get("web")) if x)
    ref = REFS[lang][0 if lead["lead_type"] in ("Alım Talebi", "İhale", scraper.OFFICIAL_KIND) else 1]
    to = f" {lead['company']}" if lead["company"] else ""
    subject, body = TEXTS[lang]
    return subject.format(brand=brand), body.format(to=to, ref=ref, brand=brand, items=ITEMS[lang], sign=sign)


# ---------- Excel ----------
COLUMNS = {"score": "Puan", "title": "Başlık", "company": "Firma", "country": "Ülke", "product": "Ürün", "lead_type": "Tür", "source": "Kaynak", "email": "E-posta", "phone": "Telefon",
           "published": "İlan Tarihi", "deadline": "Son Teklif Tarihi", "status": "Durum", "note": "Not", "reason": "Puan Nedeni", "url": "Link", "created_at": "Bulunma Tarihi"}


@st.cache_data(show_spinner=False, max_entries=3)
def make_excel(rows):
    df = pd.DataFrame(rows, columns=list(COLUMNS)).rename(columns=COLUMNS)
    # Webden gelen metin Excel'de formül olarak çalışmasın, geçersiz karakter dosyayı bozmasın
    df = df.map(lambda v: ("'" + v if v.startswith("=") else re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", v)) if isinstance(v, str) else v)
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as w:
        df.to_excel(w, index=False, sheet_name="Talepler")
        ws = w.sheets["Talepler"]
        ws.freeze_panes, ws.auto_filter.ref = "A2", ws.dimensions
        for i, name in enumerate(df.columns):
            ws.column_dimensions[ws.cell(1, i + 1).column_letter].width = {"Başlık": 55, "Link": 45, "Puan Nedeni": 40, "Firma": 28, "E-posta": 30}.get(name, 17)
    return buf.getvalue()


def md(s):
    """Webden gelen metni düz yazı olarak gösterir (biçim/link/görsel enjekte edemez)."""
    return re.sub(r"([\\`*_{}\[\]()<>#+\-!|$~:])", r"\\\1", s or "")


# ---------- Ekranlar ----------
def screen_search():
    last = db.get_setting("last_search", {})
    saved = [c for c in last.get("countries", ["Almanya"]) if c in scraper.COUNTRIES or c == scraper.ALL]
    countries = st.multiselect("Hedef ülkeler", [scraper.ALL, *scraper.COUNTRIES], default=saved, placeholder="Ülke seçin")
    depth = {"Hızlı": 6, "Normal": 12, "Derin": 24}
    names = list(depth)
    level = st.segmented_control("Arama derinliği", names, default=next((n for n in names if depth[n] == last.get("count")), "Normal"), required=True, width="stretch")
    tenders = st.toggle("Devlet ihalelerini de getir", last.get("tenders", True), help="Kapalıyken sadece ithalat talepleri ve alıcı firmalar aranır.")
    st.caption("Her aramada farklı sorgular denenir; tekrar bastıkça yeni sonuçlar gelir.")
    if st.button("🔍 Alıcıları Bul", type="primary", width="stretch", disabled=job["running"]):
        if not countries:
            st.warning("En az bir ülke seçin.")
        else:
            launch(countries, depth[level], ai_config(), tenders)
            st.rerun()
    search_status()


@st.fragment(run_every=2 if job["running"] else None)
def search_status():
    if job["running"]:
        st.progress(job["pct"], text=f"%{int(job['pct'] * 100)}")
        st.caption(job["msg"])
        st.info("Arama birkaç dakika sürebilir. Bulunanlar anında **Talepler** ekranına düşer.")
        st.session_state.was_running = True
        return
    if st.session_state.pop("was_running", False):
        st.rerun()  # ekranı bir kez tamamen yenile
    res = job["result"]
    if not res:
        return
    if res["new"]:
        st.success(f"✅ {res['new']} yeni talep bulundu. **Talepler** ekranına bakın.")
    elif res["scanned"]:
        st.info("Bu turda yeni talep çıkmadı. Başka bir ülke veya “Derin” aramayı deneyin.")
    else:
        st.warning("Hiç sonuç alınamadı.")
    st.caption(f"Taranan: {res['scanned']} · Elenen: {sum(res['rejected'].values())}" + (f" · Yapay zekâ ile incelenen: {res['ai_used']}" if res["ai_used"] else ""))
    if res["errors"]:
        with st.expander(f"⚠️ {len(res['errors'])} uyarı"):
            for e in res["errors"]:
                st.text(e)
    if res["rejected"]:
        with st.expander("Neler elendi?"):
            for why, n in sorted(res["rejected"].items(), key=lambda x: -x[1]):
                st.markdown(f"**{n}** · {md(why)}")
            st.divider()
            for why, title, url in res["samples"]:
                if title:
                    st.caption(f"{md(why)}: {md(title)}")


def on_status(lead_id):
    db.update_lead(lead_id, status=st.session_state[f"s{lead_id}"])
    changed()


def on_note(lead_id):
    db.update_lead(lead_id, note=st.session_state[f"n{lead_id}"])
    changed()


def card(lead):
    i = lead["id"]
    with st.container(border=True):
        dot = "🟢" if lead["score"] >= 7 else "🟡" if lead["score"] >= 5 else "🟠"
        st.markdown(f"{dot} **{lead['score']}/10** · {md(lead['lead_type'])}")
        st.markdown(f"### {md(lead['company'] or lead['title'])}")
        if lead["company"]:
            st.markdown(md(lead["title"]))
        st.markdown(f"🌍 {md(lead['country'])}  \n🍪 {md(lead['product'])}  \n🔎 {md(lead['source'])}")
        if lead["deadline"]:
            st.markdown(f"⏳ Son teklif: **{lead['deadline']}**")
        elif lead["published"]:
            st.markdown(f"📅 İlan tarihi: {lead['published']}")
        contact = [f"✉️ {md(lead['email'])}"] * bool(lead["email"]) + [f"📞 {md(lead['phone'])}"] * bool(lead["phone"])
        st.markdown("  \n".join(contact) or "📭 İletişim bilgisi bulunamadı, orijinal ilana bakın")
        if lead["snippet"]:
            st.caption(md(lead["snippet"]))
        st.caption("Neden bu puan: " + md(lead["reason"]))
        st.link_button("🔗 Orijinal İlana Git", lead["url"], width="stretch")
        st.selectbox("Durum", db.STATUSES, index=db.STATUSES.index(lead["status"]), key=f"s{i}", on_change=on_status, args=(i,))
        if st.button("✍️ WhatsApp/Mail Taslağı Hazırla", key=f"d{i}", width="stretch"):
            st.session_state[f"open{i}"] = not st.session_state.get(f"open{i}", False)
        if st.session_state.get(f"open{i}"):
            draft_box(lead)


def draft_box(lead):
    i = lead["id"]
    codes = list(LANGS.values())
    name = st.selectbox("Mesaj dili", list(LANGS), index=codes.index(DEFAULT_LANG.get(lead["country"], "en")), key=f"l{i}")
    subject, body = draft(lead, LANGS[name])
    if "[" in body:
        st.warning("Önce **Ayarlar** ekranında marka ve ad bilginizi doldurun.")
    text = st.text_area("Mesaj (düzenleyebilirsiniz)", body, height=300, key=f"t{i}{name}")
    email = lead["email"].split(",")[0].strip()
    st.link_button("✉️ Mail Uygulamasında Aç", f"mailto:{quote(email, safe='@')}?subject={quote(subject)}&body={quote(text)}", width="stretch")
    first = lead["phone"].split(",")[0].strip()
    number = re.sub(r"\D", "", first) if first.startswith("+") else ""  # ülke kodu yoksa WhatsApp yanlış kişiyi açar
    st.link_button("💬 WhatsApp'ta Aç", f"https://wa.me/{number}?text={quote(text)}", width="stretch")
    if not number:
        st.caption("Ülke kodlu numara yok: WhatsApp açılınca kişiyi siz seçersiniz.")
    st.text_input("Notum", lead["note"], key=f"n{i}", on_change=on_note, args=(i,), placeholder="Örn. 12 Mart'ta numune istendi")


def screen_leads():
    leads = db.get_leads()
    if not leads:
        st.info("Henüz talep yok. **Ara** ekranından ilk aramanızı başlatın.")
        return
    tab = st.segmented_control("Durum", ["Hepsi", *db.STATUSES], default="Hepsi", required=True, label_visibility="collapsed", wrap=True)
    with st.expander("Filtrele ve sırala"):
        lo = st.slider("En düşük puan", 1, 10, 4)
        fc = st.multiselect("Ülke", sorted({x["country"] for x in leads}), placeholder="Hepsi")
        ft = st.multiselect("Talep türü", sorted({x["lead_type"] for x in leads}), placeholder="Hepsi")
        fp = st.multiselect("Ürün", sorted({p for x in leads for p in x["product"].split(", ")}), placeholder="Hepsi")
        only = st.toggle("Sadece iletişim bilgisi olanlar")
        newest = st.toggle("En yeni bulunanlar üstte")
    hide = st.toggle("İhaleleri gizle", key="hide_tenders")
    today = date.today().isoformat()
    shown = [x for x in leads if (x["status"] != "Ele" if tab == "Hepsi" else x["status"] == tab) and x["score"] >= lo
             and (not fc or x["country"] in fc) and (not ft or x["lead_type"] in ft) and (not fp or set(fp) & set(x["product"].split(", ")))
             and not (hide and x["lead_type"] == "İhale") and (not only or x["email"] or x["phone"]) and not (tab in ("Hepsi", "Yeni") and x["deadline"] and x["deadline"] < today)]
    shown.sort(key=lambda x: (x["lead_type"] == "İhale", -x["score"]))  # ihaleler en altta
    if newest:
        shown.sort(key=lambda x: x["id"], reverse=True)
    st.download_button("📥 Tüm Listeyi Excel İndir", make_excel([{k: x[k] for k in COLUMNS} for x in leads]), f"ihracat-talepleri-{today}.xlsx",
                       "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", width="stretch", on_click="ignore")
    st.caption(f"{len(shown)} talep gösteriliyor")
    limit = st.session_state.get("limit", 15)
    for lead in shown[:limit]:
        card(lead)
    if len(shown) > limit and st.button("Daha fazla göster", width="stretch"):
        st.session_state.limit = limit + 15
        st.rerun()


def screen_settings():
    me = db.get_setting("profile", {})
    st.subheader("Firma bilgilerim")
    with st.form("profil"):
        new = dict(brand=st.text_input("Marka / firma adı", me.get("brand", "")), person=st.text_input("Ad soyad", me.get("person", "")), phone=st.text_input("Telefon (+90…)", me.get("phone", "")),
                   email=st.text_input("E-posta", me.get("email", "")), web=st.text_input("Web sitesi", me.get("web", "")))
        if st.form_submit_button("Kaydet", type="primary", width="stretch"):
            db.set_setting("profile", new)
            changed()
            st.success("Kaydedildi.")

    st.subheader("Otomatik arama")
    auto = st.toggle("Uygulamayı açtığımda günde bir kez kendisi arasın", db.get_setting("auto", True))
    if auto != db.get_setting("auto", True):
        db.set_setting("auto", auto)
        changed()

    st.subheader("Yapay zekâ (isteğe bağlı, ücretsiz)")
    if secret("GEMINI_API_KEY") or secret("GROQ_API_KEY"):
        st.success(f"{ai_config()[0]} açık (anahtar Secrets bölümünden geliyor).")
    elif st.session_state.get("ai_key_saved"):
        st.success(f"{st.session_state.ai_provider_saved} bu oturum için açık.")
        if st.button("Kapat", width="stretch"):
            st.session_state.ai_key_saved = ""
            st.rerun()
    else:
        st.caption("Kapalı: kural tabanlı puanlama çalışıyor. Buraya girilen anahtar kaydedilmez, sayfa kapanınca silinir. Kalıcı olması için Streamlit'in Secrets bölümüne ekleyin.")
        with st.form("ai"):
            provider = st.selectbox("Servis", ["Gemini", "Groq"])
            key = st.text_input("API anahtarı", type="password")
            if st.form_submit_button("Bu oturumda kullan", width="stretch") and key.strip():
                st.session_state.ai_provider_saved, st.session_state.ai_key_saved = provider, key.strip()
                st.rerun()

    st.subheader("Yedek")
    if backup and not backup.error:
        st.success("Otomatik GitHub yedeği açık." + (f" Son yedek: {backup.last_ok[:16].replace('T', ' ')} (UTC)" if backup.last_ok else ""))
    elif backup:
        st.error(backup.error + ". GITHUB_TOKEN ve GITHUB_REPO değerlerini kontrol edin.")
    else:
        st.warning("Otomatik yedek kapalı. Ücretsiz sunucu uyuyup yeniden kurulduğunda listeniz silinebilir. Kurulum: README, 4. adım.")
    st.download_button("💾 Yedek İndir", db.export_json(), f"yedek-{date.today()}.json", "application/json", width="stretch", on_click="ignore")
    up = st.file_uploader("Yedekten geri yükle", type="json")
    if up and st.button("Geri Yükle", width="stretch"):
        try:
            st.success(f"{db.import_json(up.getvalue().decode('utf-8'))} kayıt işlendi.")
            changed()
        except Exception as e:
            st.error(f"Yüklenemedi: {e}")


# ---------- Günde bir otomatik arama ----------
last_search = db.get_setting("last_search")
if last_search and not job["running"] and db.get_setting("auto", True):
    if datetime.now(timezone.utc) - datetime.fromisoformat(last_search["at"]) > timedelta(hours=24):
        launch(last_search["countries"], last_search["count"], ai_config(), last_search.get("tenders", True))

st.title("🍪 İhracat Radarı")
if not secret("APP_PASSWORD"):
    st.warning("Şifre ayarlanmamış: adresi bilen herkes bu uygulamayı açabilir.")
if backup and backup.error:
    st.error("Otomatik yedek çalışmıyor. Ayrıntı: Ayarlar ekranı.")
page = st.segmented_control("Menü", ["🔍 Ara", "📋 Talepler", "⚙️ Ayarlar"], default="🔍 Ara", required=True, label_visibility="collapsed", width="stretch", key="menu")
{"🔍 Ara": screen_search, "📋 Talepler": screen_leads, "⚙️ Ayarlar": screen_settings}[page]()
