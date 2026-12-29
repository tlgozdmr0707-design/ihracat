# 🍪 İhracat Radarı

Kurabiye, kuru pasta, Selanik gevreği ve biscotti için internetten alıcı, ithalatçı ve ihale bulan, telefonda çalışan ücretsiz uygulama.

## Dosyalar

| Dosya | Görevi |
|---|---|
| `app.py` | Ekranlar (Ara / Talepler / Ayarlar) |
| `scraper.py` | İnternetten toplama, eleme, puanlama |
| `db.py` | Veritabanı ve yedekleme |
| `requirements.txt` | Gerekli ücretsiz kütüphaneler |
| `.streamlit/config.toml` | Renkler |
| `tests/` | Otomatik testler (dokunmanız gerekmez) |

## iPhone'da açma

Düğme adları zamanla biraz değişebilir.

### 1. Streamlit hesabı
1. <https://share.streamlit.io> adresini açın ve **Continue with GitHub** ile girin.
2. İzin isterse onaylayın. Kart bilgisi gerekmez.

### 2. Uygulamayı yayınlama
1. **Create app** → GitHub'dan yayınlama seçeneğini seçin.
2. Doldurun:
   - **Repository:** `tlgozdmr0707-design/ihracat`
   - **Branch:** `main`
   - **Main file path:** `app.py`
3. **Advanced settings** → **Secrets** kutusuna kendi şifrenizi yazın, sonra **Deploy**'a basın:

   ```toml
   APP_PASSWORD = "buraya-kendi-sifreniz"
   ```

   Tırnaklar düz (`"`) olmalı. iPhone kıvrık tırnak (`“ ”`) yazarsa ayar çalışmaz: satırı buradan kopyalayın ya da iPhone'da **Ayarlar → Genel → Klavye → Akıllı Noktalama**'yı kapatın.

### 3. Ana ekrana ekleme
Size verilen `....streamlit.app` adresini iPhone'da **Safari** ile açın → **Paylaş** → **Ana Ekrana Ekle**.

### 4. Otomatik yedek (önemle önerilir)
Ücretsiz sunucunun diski kalıcı değildir. Uygulama uyuyup yeniden kurulduğunda listeniz ve durumlarınız silinebilir. Bunu önlemek için:

1. GitHub'da deponun **Private** olduğundan emin olun (**Settings → General → Danger Zone → Change visibility**). Yedekte firma iletişim bilgileri bulunur.
2. <https://github.com/settings/personal-access-tokens/new> adresini açın.
3. İsim: `radar-yedek`. Süre: seçebildiğiniz en uzun. **Only select repositories** → `ihracat`.
4. **Permissions → Contents → Read and write** seçin, anahtarı oluşturup kopyalayın.
5. Streamlit'te uygulamanın **Settings → Secrets** bölümüne ekleyip kaydedin:

   ```toml
   APP_PASSWORD = "buraya-kendi-sifreniz"
   GITHUB_TOKEN = "kopyaladiginiz-anahtar"
   GITHUB_REPO = "tlgozdmr0707-design/ihracat"
   ```

Anahtarı kimseyle paylaşmayın ve depodaki dosyalara yazmayın. Süresi dolunca yenisini oluşturun.
Bu adımı atlarsanız **Ayarlar → Yedek İndir** ile elle yedek alın.

### 5. Yapay zekâ (isteğe bağlı)
<https://aistudio.google.com/apikey> adresinden ücretsiz anahtar alın, Secrets'a `GEMINI_API_KEY = "..."` satırını ekleyin. Groq için `GROQ_API_KEY`. Anahtar yoksa ya da kota dolarsa kural tabanlı puanlama çalışır.

## Bilgisayarda çalıştırma (isteğe bağlı)

1. <https://www.python.org/downloads/> adresinden Python kurun. Windows'ta **Add python.exe to PATH** kutusunu işaretleyin.
2. GitHub'da yeşil **Code** → **Download ZIP** → klasöre çıkarın.
3. Windows'ta klasörün adres çubuğuna `cmd` yazıp Enter'a basın, sırayla şunları yapıştırın:

   ```
   py -m pip install -r requirements.txt
   py -m streamlit run app.py
   ```

   Mac'te Terminal'de klasöre gidip `py` yerine `python3` yazın.

## Bilmeniz gerekenler

- **Puanlar tahmindir.** Yazışmadan önce ilanı açıp kontrol edin.
- **"Distribütör Arayan"** ilanları çoğu zaman rakip üreticilere aittir, bu yüzden en fazla 5 puan alır.
- **LinkedIn** giriş istediği için sayfanın içi okunmaz, arama özeti kullanılır. İlan sitelerinde alıcı iletişimi çoğunlukla üyelik arkasındadır.
- **Resmi ithalat talepleri** T.C. Ticaret Bakanlığı'nın haftalık *Dış Talepler Bülteni*'nden gelir. Bunu Eskişehir Ticaret Odası ve EBSO herkese açık yayınlar. Talepler az olduğu için ülke seçiminize bakılmadan hepsi listelenir. Haftada yaklaşık 1-20 ithalat talebi çıkar ve çoğu gıda dışıdır.
- **İhale istemiyorsanız** Ara ekranında "Devlet ihalelerini de getir", Talepler ekranında "İhaleleri gizle" düğmesini kullanın.
- **TED** AB ve çevre ülkelerin ihalelerini kapsar. İngiltere, ABD ve Körfez için web araması kullanılır.
- **Arama motoru geçici engel koyabilir.** 30-60 dakika bekleyip tekrar deneyin.
- **Günlük arama**, uygulamayı açtığınızda başlar; uygulama kapalıyken arama yapılmaz.
- İlk mesajda toplu gönderimden kaçının. AB ve İngiltere'de ticari e-posta kuralları (GDPR vb.) geçerlidir.
