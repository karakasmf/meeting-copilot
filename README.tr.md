# Meeting Copilot

[English](README.md) · **Türkçe**

Online toplantılar (Zoom, Teams, Meet, tarayıcı… hepsi) için **canlı altyazı, çeviri ve yapay zekâ destekli cevap önerisi**. Windows masaüstü uygulaması.

- **Altyazı** bilgisayarınızda, Whisper ile ekran kartında çalışır: ses dışarı çıkmaz, ücretsizdir.
- **Çeviri** ve **cevap önerisi** Claude API ile yapılır. Kendi API anahtarınızı girersiniz.

> Sürüm 1.0.0: Start / Stop ile dinleme, tek tıkla çeviri aç/kapat, altyazı, çeviri, cevap önerisi, bağlam dosyaları ve profiller, kısayollar,
> harcama takibi ve limitleri, ekran paylaşımında gizleme, ilk açılış sihirbazı, tepsi simgesi,
> Setup.exe ile kurulum, güncelleme kontrolü, neyin silineceğini soran kaldırma. Değişiklikler: [CHANGELOG.md](CHANGELOG.md).

**İçindekiler:** [Setup.exe indirme](#setupexe-indirme) · [Hızlı başlangıç](#hızlı-başlangıç) · [Kurulum](#kurulum-windows) ·
[Pencere ve düğmeler](#pencere-ve-düğmeler) · [Altyazı](#altyazı) · [Çeviri](#çeviri) ·
[Cevap önerisi](#cevap-önerisi) · [Bağlam dosyaları ve profiller](#bağlam-dosyaları-ve-profiller) ·
[Ayarlar](#ayarlar-) · [Kısayollar](#kısayollar) · [Harcama](#harcama-ve-limitler) ·
[Ekran paylaşımında gizleme](#ekran-paylaşımında-gizleme) · [Klasörler](#klasörler-ve-dosyalar) ·
[Komut satırı](#komut-satırı) · [Sorun giderme](#sorun-giderme) · [Gizlilik](#gizlilik) · [Lisans](#lisans)

---

## Setup.exe indirme

En güncel **`MeetingCopilot-Setup-<sürüm>.exe`** dosyasını bu deponun **Releases** sayfasından indirin
(depo sayfasının sağ tarafı → *Releases*). Python ya da başka bir yazılım gerekmez.

Geliştiriciler kaynak koddan da çalıştırabilir: bkz. [Geliştirici kurulumu](#b-geliştirici-kurulumu-setupbat).

---

## Hızlı başlangıç

1. **Setup.exe** ile kurun (Python gerekmez) ya da geliştirici kurulumu için `setup.bat` kullanın.
2. Masaüstündeki **Meeting Copilot** kısayoluyla başlatın.
3. İlk açılışta **kurulum sihirbazı** açılır: diller, Claude API anahtarı (isteğe bağlı), bağlam dosyaları,
   gizlilik ve harcama limiti. Yaklaşık bir dakika sürer, her şey sonradan ⚙ içinden değiştirilebilir.
4. Kulaklık takın ve **Me** düğmesinin açık (mavi) olduğundan emin olun.
5. Toplantıda size soru sorulduğunda **Ctrl+Alt+Enter**'a basın. Öneri sağ panele gelir.

---

## Kurulum (Windows)

### A) Setup.exe ile (önerilen, Python gerekmez)

1. `MeetingCopilot-Setup-<sürüm>.exe` dosyasını çalıştırın. Yönetici izni istemez, programı kendi kullanıcı
   klasörünüze kurar, masaüstü ve Başlat menüsü kısayollarını ekler.
2. İlk açılışta Whisper modeli indirilir (~1,6 GB GPU / ~0,5 GB CPU). Durum satırında ilerleme görünür.
3. **NVIDIA ekran kartınız varsa:** ⚙ → **GPU acceleration → Download GPU libraries (~1 GB)** düğmesine basın,
   indirme bitince **Restart now**. NVIDIA kütüphaneleri lisans ve boyut nedeniyle kurulum paketinde yoktur;
   NVIDIA'nın resmi paketlerinden indirilir. Ekran kartı yoksa program işlemcide (daha küçük modelle) çalışır.
4. **Güncelleme:** yeni `MeetingCopilot-Setup-<sürüm>.exe` dosyasını indirip çalıştırın. Eski sürümün üzerine
   aynı klasöre kurulur (önce kaldırmanız gerekmez), Meeting Copilot açıksa kapatır; ayarlarınız, API anahtarınız,
   dökümleriniz ve indirilen modeller korunur.
5. **Kaldırma:** Windows Ayarlar → Uygulamalar → Yüklü uygulamalar → Meeting Copilot → Kaldır (ya da Başlat
   menüsündeki "Uninstall Meeting Copilot"). Ardından kişisel verilerinizi onay kutularıyla listeleyen bir pencere
   açılır: dökümler, bağlam dosyaları, indirilen modeller (~1,5 GB), GPU kütüphaneleri (~1 GB), ayarlar ve
   günlükler, kayıtlı API anahtarı. İşaretlemediğiniz hiçbir şey silinmez. Kendi seçtiğiniz bir bağlam klasörü asla silinmez.
6. Kod imzalama sertifikası olmadığı için Windows ilk çalıştırmada "Windows kişisel bilgisayarınızı korudu"
   uyarısı gösterebilir: **Ek bilgi → Yine de çalıştır**.

**Setup.exe'yi derlemek** (bir kez, geliştirici kurulumu yapılmış bilgisayarda):

1. [Inno Setup 6](https://jrsoftware.org/isdl.php) kurun (`winget install JRSoftware.InnoSetup`).
2. `build_installer.bat` dosyasını çalıştırın. Çıktı: `dist\MeetingCopilot-Setup-<sürüm>.exe`.
   Inno Setup yoksa sadece program klasörü (`dist\MeetingCopilot\MeetingCopilot.exe`) hazırlanır.
3. GitHub'da `.github\workflows\build-windows.yml` iş akışı aynı Setup.exe'yi bulutta derler:
   **Actions → Build Windows installer → Run workflow** ile ya da bir sürüm etiketi (ör. `v1.0.0`) gönderildiğinde
   kendiliğinden. Etiketle başlayan derleme, Setup.exe ekli Release'i de oluşturur.

### B) Geliştirici kurulumu (setup.bat)

1. **Python 3.11–3.13** kurulu olmalı ([python.org](https://www.python.org/downloads/), kurulumda
   "Add python.exe to PATH" işaretli). NVIDIA sürücüsü güncel olmalı; CUDA Toolkit gerekmez.
2. `setup.bat` dosyasına çift tıklayın (ya da PowerShell'de `.\setup.bat`). Betik şunları yapar:
   - `.venv` sanal ortamını oluşturur ve paketleri kurar,
   - NVIDIA GPU varsa GPU kütüphanelerini kurar (~1 GB),
   - sistem kontrolü yapar ve Whisper modelini indirir (ilk seferde ~1,6 GB).
3. Kontrol çıktısında `Model ready : large-v3-turbo · CUDA` satırını görmelisiniz.
   `CPU` yazıyorsa program çalışır ama daha yavaş ve daha düşük doğrulukla çalışır.

**Güncelleme:** Yeni sürüm dosyaları geldiğinde `setup.bat`'ı bir kez daha çalıştırın. Yeni paketleri kurar,
mevcut ayarlarınız ve dosyalarınız korunur.

**Başlatma:** Masaüstündeki ya da Başlat menüsündeki **Meeting Copilot** kısayolunu kullanın. Kısayol
programı arkada komut penceresi açmadan başlatır. Program zaten açıksa kısayol mevcut pencereyi öne getirir.
Kısayollar silinirse `create_shortcuts.bat` ile yeniden oluşturabilirsiniz.
`run.bat` de çalışır: komut penceresinde günlük satırlarını görmek ya da parametre vermek için kullanılır.

**Kapatma:** Penceredeki **✕** düğmesiyle. Ayarlar ve Hotkeys pencerelerini kapatmak programı kapatmaz.
Ana pencere görev çubuğunda görünmez. **Ctrl+Alt+H** ile gizlenip gösterilir.

---

## Pencere ve düğmeler

```
┌───────────────────────────────────────────────────────────────────────────────────────────────────┐
│ ● Meeting Copilot  Start  Translate [English]→[Turkish]  Me A− A+ ◐ Clear Transcripts Hotkeys ⚙ ✕ │
├──────────────────────────────────────────┬────────────────────────────────────────────────────────┤
│ LIVE TRANSCRIPT + TRANSLATION (TR)       │ SUGGESTED ANSWER          Sonnet 5.5 · …               │
│ Them 14:02                               │ • …                                                    │
│ Could you summarize your proposal?       │ • …                                                    │
│ Önerinizi özetler misiniz?               │ Turkish: …                                             │
│ Me 14:02                                 │                                                        │
│ Sure, …                                  │ [Ask Claude about this meeting…] [Suggest]             │
├──────────────────────────────────────────┴────────────────────────────────────────────────────────┤
│ Listening · large-v3-turbo · CUDA · latency ~0.8 s · spent $0.0123 this session                   │
└───────────────────────────────────────────────────────────────────────────────────────────────────┘
```

| Öğe | Ne yapar |
|---|---|
| **●** (başlıkta) | Yeşil: dinliyor. Gri: durdurulmuş ya da model yükleniyor. |
| **Start / Stop** | Dinlemeyi başlatır ve durdurur. Program açıldığında **Start**'a basana kadar hiçbir ses alınmaz (değiştirmek için: ⚙ → Startup). **Stop**'tan sonra hoparlör ve mikrofon bırakılır; sonraki **Start** yeni bir döküm dosyası açar. |
| **Translate** | Çeviriyi açar ve kapatır. Mavi: açık. Sağdaki menüden bir dil seçmek de çeviriyi açar. |
| **Dil çifti** | Sol menü konuşulan dil, sağ menü çeviri dili. Ayrıntı: [Altyazı](#altyazı), [Çeviri](#çeviri). |
| **Me** | Mikrofonu (kendi sesinizi) açar ve kapatır. Mavi: açık. |
| **A− / A+** | Yazı boyutunu küçültür ve büyütür. |
| **◐** | Pencere saydamlığını değiştirir (4 kademe). |
| **Clear** | Sol ve sağ paneldeki metni temizler, süren öneriyi durdurur. Döküm dosyası etkilenmez. |
| **Transcripts** | Toplantı dökümlerinin bulunduğu klasörü açar. |
| **Hotkeys** | Kısayolları gösterir ve değiştirmenizi sağlar (F1 ile de açılır). |
| **⚙** | Ayarlar: API anahtarı, demo modu, ses aygıtları, diller, modeller, bağlam dosyaları, harcama, GPU, gizlilik. |
| **✕** | Programı kapatır. Pencere konumu, boyutu ve seçimler kaydedilir. |

- **Tepsi simgesi:** Görev çubuğunun sağ altındaki simgeye tıklamak pencereyi gösterir/gizler. Sağ tık menüsünde
  Dinlemeyi başlat/durdur, Cevap öner, Ayarlar, Hotkeys, Kurulum sihirbazı, Dökümler ve Çıkış bulunur. Ana pencere görev
  çubuğunda görünmediği için kaybolursa buradan geri getirebilirsiniz.
- **Taşıma:** Pencereyi boş bir yerinden (başlık çubuğu ya da kenarlar) tutup sürükleyin.
- **Boyutlandırma:** Sağ alt köşedeki tutamaçtan büyütüp küçültebilirsiniz.
- **Panel genişliği:** Sol ve sağ panel arasındaki ince çizgiyi sürükleyin. Sağ paneli tamamen kapatmak için çizgiyi sağa sonuna kadar çekin.
- **Durum satırı:** Durum, model ve aygıt, ortalama gecikme, harcama ve uyarılar burada görünür. Hatalar kırmızı, limit uyarısı sarı renkte gösterilir.

---

## Altyazı

- **Them**: hoparlöre veya kulaklığa giden ses, yani karşı taraf. **Me**: mikrofon, yani siz.
- Konuşmacının yanında **tespit edilen dil**, o dilin kendi adıyla yazılır: `Them (Deutsch)`, `Me (English)`,
  `Me (Türkçe)`. Karşı taraf kendi arasında başka bir dile geçtiğinde bunu buradan görürsünüz (`Auto` modunda).
  Dil sabitlenmişse etiket her zaman o dili gösterir, çünkü metin de o dilde yazılır.
- Konuşma sürerken yaklaşık her saniye **gri, italik bir ara metin** görünür. Konuşan kişi kısa bir süre
  (~0,6 sn) susunca cümle **kesinleşir** ve beyaza döner. Çeviri ve döküm kaydı yalnızca kesinleşen cümleler için yapılır.
- **Toplantının dili (Them):** Sol üstteki menüden seçilir. `Auto` dili her cümlede kendisi tespit eder.
  Toplantının dili belliyse sabitlemek (ör. `English`) daha hızlı ve daha kararlı sonuç verir.
  Değişiklik program çalışırken anında uygulanır.
- **Kendi dilim (Me):** ⚙ → **Languages → My language (Me)**. Varsayılan `Auto`. Toplantı İngilizce olsa bile
  kendi konuşmanız bu ayara göre yazılır.
- **Kopyalama:** Herhangi bir metni fareyle seçip **Ctrl+C**'ye basın; biçimsiz düz metin olarak kopyalanır. Yeni konuşma
  gelirken seçim yerinde kalır. Altyazıya tıklamak ya da yukarı kaydırmak listeyi durdurur; başka bir yere
  (öneri paneli, bir düğme, masaüstü) tıklamak ya da **↓ Latest** düğmesi en yeni satırlara geri döndürür. Bir satıra **sağ tıklayarak** **Copy this sentence** (yalnızca cümle),
  **Copy sentence + translation** ya da **Copy whole transcript** seçebilirsiniz. Üç kez tıklamak bütün satırı seçer.
- **Dil sabitlenmişken başka bir dil konuşulursa** (ör. toplantı `English`, karşı taraf kendi arasında Almanca konuşuyor):
  Whisper o konuşmayı da İngilizce yazmaya zorlanır ve pratikte İngilizceye çevirerek yazar. Çeviri genelde
  anlamı verir ama özel isimlerde ve hızlı konuşmada hatalı olabilir. Birden fazla dilin konuşulacağı toplantılarda
  `Auto` seçin: her cümle kendi dilinde yazılır, Claude da hangi dilde olursa olsun seçtiğiniz dile çevirir.
- `Auto` modunda dil tespit edilene kadar (genelde cümlenin ilk 1–2 saniyesi) gri ara metin gösterilmez.
  Bu, yanlış dilde ara metin görünmesini önler.
- **Kulaklık kullanın.** Hoparlörden gelen ses mikrofona girerse karşı tarafın sözleri "Me" olarak da
  yazılır. Hoparlör kullanmak zorundaysanız **Me** düğmesini kapatın.
- Uzun ve aralıksız konuşmalar 12 saniyede bir bölünür, bölmede ses kaybı olmaz.
- Her toplantının dökümü otomatik olarak kaydedilir (bkz. [Klasörler](#klasörler-ve-dosyalar)). ✕ ile kapatırken söylenmekte olan son cümle de dökümde yer alır.
- **Kulaklık takıp çıkarmak:** Toplantı sırasında Windows'un varsayılan hoparlörü veya mikrofonu değişirse (ör. Bluetooth kulaklık bağlandı) program birkaç saniye içinde yeni aygıta geçer. Belirli bir aygıt seçmek için ⚙ → **Audio devices**.

---

## Çeviri

- Sağ üstteki menüden **çeviri dilini** seçin. Her kesinleşen cümlenin altında çevirisi **yeşil** renkte görünür.
  Gecikme cümle bittikten sonra yaklaşık 1 saniyedir.
- **Translate** düğmesi ya da **Ctrl+Alt+L** çeviriyi kapatıp açar; en son seçtiğiniz dil korunur.
- Varsayılan olarak sadece **Them** çevrilir. Kendi konuşmanızın da çevrilmesini istiyorsanız
  ⚙ → **Also translate my own speech (Me)** seçeneğini açın.
- Cümle zaten çeviri dilindeyse (ör. Türkçe konuşma, çeviri dili Türkçe) çevrilmez, maliyet oluşmaz.
- Çeviri önceki birkaç cümleyi de bağlam olarak kullanır. Yarım cümleler ve tanıma hataları bu sayede daha doğru çevrilir.
- **Terim sözlüğü:** Bağlam klasöründeki `glossary.md` dosyasına uyulur. Ayrıntı: [Sözlük](#sözlük-glossarymd).
- Çeviri için Claude API anahtarı gerekir. Anahtar yoksa altyazı çalışmaya devam eder, durum satırında
  "translation: add API key in ⚙" yazar.
- **Kredi yüklemeden denemek:** ⚙ → **Demo mode** seçeneğini açın (ya da `.\run.bat --demo`). Claude'a istek gönderilmez. Her cümlenin
  altında "DEMO — the Turkish translation … will appear here" satırı, sağ panelde örnek bir cevap görünür.
  Demo modu çeviri **yapmaz**, sadece çevirinin nerede ve ne zaman görüneceğini gösterir.

---

## Cevap önerisi

Size soru sorulduğunda Claude son birkaç dakikanın dökümünü ve bağlam dosyalarınızı okuyup
söyleyebileceğiniz noktaları sağ panele yazar.

**İki kullanım şekli:**

1. **Hızlı öneri:** **Ctrl+Alt+Enter** ya da **Suggest** düğmesi. Claude son soruya veya konuya cevap taslağı hazırlar.
   Belirli bir cümleye (örneğin daha önce sorulmuş bir soruya) cevap istiyorsanız, altyazıda o cümleye **sağ tıklayıp**
   **Suggest a reply to this sentence** seçin; ya da bir metni seçip **Suggest a reply to the selected text** deyin.
2. **Kendi sorunuz:** **Ctrl+Alt+K** ile soru kutusuna geçin (ya da kutuya tıklayın), isteğinizi yazıp **Enter**'a basın. Örnekler:
   - "how do I explain the budget briefly?"
   - "suggest a polite way to say we need more time"
   - "bu soruya Türkçe kısa bir cevap öner"
   - "what did they ask about the dataset?"

   Kutu boşken Enter'a basmak, Suggest ile aynı işi yapar.

**Çıktı:**
- Toplantının dilinde, birinci tekil şahısla yazılmış 3–5 kısa madde (en fazla ~90 kelime). Sol üstteki menüden
  toplantı dili seçildiyse (`Auto` değilse) öneriler her zaman o dilde gelir; `Auto`'da Claude dili dökümden anlar.
- Toplantı dili çeviri dilinizden farklıysa, sonda o dilde bir satırlık özet: "Turkish: …".
- En altta ilk kelimelerin kaç saniyede geldiği ve isteğin maliyeti.
- Cevap akarak gelir. İlk maddeler genelde 1–3 saniyede görünür.

**İpuçları:**
- Soru biter bitmez basın. "Good question, let me think…" gibi bir girişle birkaç saniye kazanırsınız.
- Süren bir öneriyi durdurmak için pencere odaktayken **Esc**'e basın. Yeni bir istek eskisini otomatik olarak iptal eder.
- Claude, belgelerinizde olmayan yayın, sayı veya deneyim uydurmaz. Bilgi yoksa genel ve doğru bir cevap verir.
- Beyaz yazılan her şey olduğu gibi yüksek sesle söylenebilir. Claude yine de size yönelik bir not eklerse
  (ör. "Keep it short", "Mention that…"), bu not **gri ve italik** gösterilir; yanlışlıkla okumazsınız. Sizin dilinizdeki özet yeşildir.
  Bu yüzden bağlam dosyaları ne kadar iyi olursa öneriler o kadar isabetli olur.
- Öneri için gönderilen döküm süresi varsayılan olarak 3 dakikadır (`answer_minutes` ayarı).
- **Model:** Öneriler için Sonnet 5.5 önerilir (daha iyi cevaplar); Haiku 5.5 daha hızlı ve ucuzdur ama önerileri daha
  zayıftır. Çeviri için Haiku 5.5 yeterlidir. İkisi de ⚙ → **Models** bölümünden seçilir.
- **Suggestion quality (öneri kalitesi):** Claude'un cevaptan önce ne kadar düşüneceği. **Fast** (varsayılan) birkaç
  saniyede başlar; **Balanced** biraz daha düşünüp daha özenli cevap verir, birkaç saniye geç başlar ve biraz daha
  pahalıdır. Model cevabın ne kadar yetenekli olabileceğini, kalite ise bu yeteneğin ne kadarının kullanılacağını
  belirler. Sağ panelin üstündeki etiket ikisini birlikte gösterir, ör. `Sonnet 5.5 · Fast`.
  Çeviri için de aynı seçenek var (**Translation quality**). Özel bir ihtiyacınız yoksa **Fast**'ta bırakın;
  Balanced'da her altyazı satırının çevirisi birkaç saniye geç gelir.
- Sağ panelin üstünde kullanılan model ve **profil menüsü** var. Profili toplantı başlamadan buradan tek tıkla değiştirebilirsiniz. Menü açılırken yeni oluşturduğunuz profil klasörleri de listeye gelir.

---

## Bağlam dosyaları ve profiller

Bağlam dosyaları, Claude'un cevap önerirken kullandığı belgelerdir: özgeçmiş, proje özetleri, notlar.
**Profiller**, toplantıya göre değişen dosyaları gruplamanızı sağlar. Her toplantıda her şeyi göndermek yerine
sadece ilgili dosyalar gider. Bu hem cevapları isabetli tutar hem maliyeti düşürür.

### Klasör yapısı

⚙ → **Context files** bölümünde klasörün yolu görünür. Varsayılan konum `Belgeler\MeetingCopilot\context`:

```
context\
├── glossary.md          terim sözlüğü (çeviri ve cevaplarda her zaman kullanılır)
├── _general\            HER toplantıda gönderilir
│   ├── ozgecmis.pdf
│   └── kendimi-tanitma.md
├── client-meeting\      profil: sadece seçildiğinde gönderilir
│   ├── proje-ozeti.md
│   └── toplanti-notu.md
└── project-x\           profil
    └── proje-notlari.docx
```

- **`_general`**: Her toplantıda işe yarayan dosyalar: özgeçmiş, 3–4 cümlelik tanıtım, unvan, araştırma alanları.
- **Profil klasörleri**: Belirli bir toplantı türüne özel dosyalar. Klasörün adı profilin adıdır, istediğiniz kadar açabilirsiniz. Alt klasörler de taranır.
- Desteklenen dosyalar: `.md .txt .pdf .docx`.

### Profil oluşturma ve seçme

1. ⚙ → **Context files → Open folder** ile klasörü açın.
2. Yeni bir klasör oluşturun (ör. `client-meeting`) ve ilgili dosyaları içine koyun.
3. Ayarlarda **Reload**'a basın. Klasör **Profile** listesinde görünür.
4. Profili seçin. Altında yüklenen dosyalar ve yaklaşık token sayıları listelenir.
   Okunamayan dosyalar kırmızı, kısaltılan dosyalar sarı uyarıyla gösterilir.
5. **Save**'e basın. Profil, ana penceredeki sağ panelin üstündeki menüden de seçilebilir.

**(only _general)** seçilirse sadece genel dosyalar gönderilir. Öneri sırasında Claude'a giden içerik:
`_general` + seçili profil + `glossary.md` + son birkaç dakikanın dökümü.

### Diğer klasör işlemleri

- **Change folder…**: Bağlam klasörünü başka bir yere taşır (ör. bir proje klasörü).
- **Default**: Varsayılan klasöre döner.
- **Edit glossary**: `glossary.md` dosyasını açar, yoksa örnek bir dosya oluşturur.

### İyi bağlam dosyası için ipuçları

- **Özet, tam metinden iyidir.** 30 sayfalık bir makale yerine yarım sayfalık özet koyun: amaç, yöntem, ana sonuçlar, önemli rakamlar.
- **Toplantı notu ekleyin.** Profil klasörüne kısa bir `toplanti-notu.md` koyun: kiminle görüşüyorsunuz, amacınız ne,
  vurgulamak istediğiniz 3 nokta, kaçınılacak konular. Öneriler buna göre şekillenir.
- **Taranmış PDF'ler okunmaz.** Fotoğraftan oluşan PDF'lerden metin çıkarılamaz. Bunları Word ya da metin dosyası olarak koyun.
- Dosyalar toplantı sırasında güncellenebilir. Değişiklik bir sonraki öneride devreye girer.
- Toplam sınır yaklaşık 60 bin tokendır (~240 bin karakter). Fazlası kısaltılır.
- Bağlam 1 saatlik önbelleğe alınır: ilk öneri biraz daha pahalı, sonrakiler çok ucuz ve hızlıdır.

### Sözlük (glossary.md)

Çeviri ve cevaplarda uyulacak kurallar. `#` ile başlayan satırlar yorumdur ve gönderilmez. Serbest metin yazabilirsiniz:

```
Keep in English: API, KPI, SQL, CRM, SaaS
feature = öznitelik
deadline = teslim tarihi
budget = bütçe
My name is Jane Doe; transcripts may write it as "Jane Do".
```

Dosya toplantı sırasında da düzenlenebilir. Bir sonraki cümlede devreye girer.

---

## Ayarlar (⚙)

| Bölüm | İçerik |
|---|---|
| **Audio devices** | Toplantı sesinin (Them) ve mikrofonun (Me) geleceği aygıt. Varsayılan: Windows'un seçtiği aygıt. Değişiklik program çalışırken uygulanır. |
| **Claude API key** | Anahtar girişi, **Show** (göster), **Test connection** (anahtarı ve krediyi 1 tokenlık bir istekle dener). Anahtar Windows Kimlik Bilgisi Yöneticisi'nde saklanır. **Demo mode:** Claude'a istek göndermeden çeviri ve önerinin yerini gösterir (ücretsiz). |
| **Languages** | Kendi konuşma diliniz (Me). Toplantı dili ve çeviri dili ana penceredeki menülerden seçilir. |
| **Models** | Çeviri ve cevap önerisi için ayrı model seçimi; **Translation quality** ve **Suggestion quality** (Fast / Balanced). Kendi sesimi de çevir seçeneği. |
| **Context files** | Klasör yolu, klasör değiştirme ve açma, sözlük, profil seçimi, yüklenen dosyalar. |
| **Spending** | Bu oturum, bu ay ve tüm zamanların harcaması; Billing sayfası; harcama limitleri. |
| **GPU acceleration** | Konuşma tanımanın GPU'da mı CPU'da mı çalıştığı; Setup.exe kurulumunda GPU kütüphanelerini indirme ve yeniden başlatma. |
| **Startup** | Program açılır açılmaz dinlemeye başlama (varsayılan: kapalı). |
| **Privacy** | Ekran paylaşımında gizleme. |
| **Run setup wizard…** | İlk açılış sihirbazını yeniden açar. |
| **About** | Sürüm numarası ve resmi GitHub sayfası. **Check for updates** sürümünüzü GitHub'daki son sürümle karşılaştırır, daha yenisi varsa **Download** düğmesi çıkar. **Report a bug** GitHub Issues sayfasını açar ve sistem bilgisini (sürüm, Windows, Python, konuşma modeli ve aygıt; API anahtarı, dosya yolu veya kişisel bilgi yok) panoya kopyalar. Ayrıca **Open log folder**, **View license**, **Third-party licenses**, **What's new** (sürüm notları) ve kısa bir gizlilik özeti. |

Menüler ve sayı kutuları (modeller, diller, limitler…) yalnızca tıklayarak veya klavyeyle değişir. Fare tekerleği bunların üzerindeyken değeri değiştirmez, sayfayı kaydırır; böylece değerler yanlışlıkla değişmez.

**Modeller:**

| Model | Önerilen kullanım |
|---|---|
| Claude Haiku 5.5 | Çeviri (varsayılan): en hızlı ve en ucuz |
| Claude Sonnet 5.5 | Cevap önerisi (varsayılan): daha kaliteli, Haiku'nun ~20 katı maliyet |
| Claude Opus 5.5 | En yüksek kalite, Haiku'nun ~40 katı maliyet |

### API anahtarı alma

1. [platform.claude.com](https://platform.claude.com) → **Settings → Billing** üzerinden kredi yükleyin.
   Bu, claude.ai üyeliğinden ayrıdır. claude.ai'deki "usage credits" API'de geçmez.
2. **Settings → API Keys** üzerinden bir anahtar oluşturun. Anahtar sadece bir kez gösterilir.
3. ⚙ → **Claude API key** alanına yapıştırın, **Test connection** ile deneyin, **Save**'e basın.

---

## Kısayollar

Global kısayollar, Zoom veya Teams öndeyken de çalışır. **Hotkeys** düğmesi ya da **F1** listeyi açar.

| Varsayılan | İşlem |
|---|---|
| Ctrl+Alt+Enter | Son soruya cevap önerisi |
| Ctrl+Alt+K | Claude'a soru sor (pencereyi öne getirir, soru kutusuna geçer) |
| Ctrl+Alt+P | Dinlemeyi başlat / durdur |
| Ctrl+Alt+L | Çeviriyi aç / kapat |
| Ctrl+Alt+M | Kendi sesimi (Me) aç / kapat |
| Ctrl+Alt+H | Pencereyi göster / gizle |
| F1 (pencerede) | Hotkeys penceresini aç |
| Enter (soru kutusunda) | Soruyu gönder |
| Esc (pencerede) | Süren öneriyi durdur |

**Kısayol değiştirme:** Hotkeys penceresinde ilgili kutuya tıklayın ve yeni tuş kombinasyonuna basın.
**✕** kısayolu kaldırır, **Reset to defaults** varsayılanlara döner, **Save** kaydeder.

- Ctrl+Alt ya da Ctrl+Shift ile bir tuş, veya bir F tuşu kullanın. Değiştiricisiz tuşlar yazı yazarken tetikleneceği için kabul edilmez.
- Aynı kombinasyon iki işleme atanamaz.
- Bir kombinasyonu başka bir program zaten kullanıyorsa o kısayol çalışmaz; Hotkeys penceresi bunu sarı uyarıyla gösterir. Başka bir kombinasyon seçin.
- Ana pencere gizliyken (Ctrl+Alt+H) cevap önerisi istenirse pencere otomatik olarak görünür.
- Ctrl+Alt+Space kullanmayın: Claude masaüstü uygulamasının kısayoludur.
- Bazı klavye düzenlerinde AltGr, Ctrl+Alt ile aynıdır; örneğin Türkçe Q klavyede. Q (@), E (€), T (₺), A (æ), S (ß) gibi AltGr ile işaret yazılan
  tuşlar seçilirse pencere uyarır. Kaydedebilirsiniz, ama o işareti yazarken kısayol da tetiklenir.

---

## Harcama ve limitler

- **Durum satırı:** bu oturumun harcaması. Aylık limit tanımlıysa ay toplamı da görünür (ör. `$0.31 / $5.00 this month`).
- **⚙ → Spending:** bu oturum, bu ay ve tüm zamanların toplamı, istek ve token sayıları.
  Tutarlar vergi hariçtir, token kullanımından hesaplanır ve sadece Meeting Copilot'un harcamasını kapsar.
- **Kalan bakiye:** Claude API bakiyeyi uygulamalara bildirmiyor. **Open billing page** düğmesi
  platform.claude.com'daki Billing sayfasını açar.
- **Harcama limitleri:** **Monthly limit** aylık, **Per-meeting limit** toplantı başına üst sınırdır (0 = limitsiz).
  - Limitin %80'ine gelindiğinde durum satırı sarıya döner.
  - Limit dolunca çeviri ve cevap önerisi durur, altyazı çalışmaya devam eder. Durum satırında "limit reached, AI paused" yazar.
  - Limiti ayarlardan yükseltince devam eder.
- Ek güvence için platform.claude.com'da hesap düzeyinde de bir harcama limiti koyabilirsiniz. O limit aynı anahtarı kullanan her şeyi kapsar.

**Tahmini maliyet** (1 saatlik İngilizce toplantı, Haiku çeviri + Sonnet cevap, ~20 öneri): **~$0,30–0,40**.
Sadece altyazı kullanılırsa maliyet sıfırdır.

---

## Ekran paylaşımında gizleme

⚙ → **Privacy → Hide this window from screen sharing and screenshots** açıkken Zoom, Teams, Meet ve
ekran kaydediciler pencereyi görmez. Siz kendi ekranınızda görmeye devam edersiniz. Ayarlar ve Hotkeys pencereleri de gizlenir.
Windows 10 (2004) ve sonrası gerekir. İlk kullanımda bir test toplantısında ekranınızı paylaşarak deneyin.

---

## Klasörler ve dosyalar

| Konum | İçerik |
|---|---|
| `Belgeler\MeetingCopilot\transcripts\` | toplantı dökümleri |
| `Belgeler\MeetingCopilot\context\` | bağlam dosyaları, profiller ve `glossary.md` |
| `Belgeler\MeetingCopilot\models\` | Whisper modelleri |
| `Belgeler\MeetingCopilot\logs\app.log` | günlük (sorun bildirirken bu dosyayı gönderin) |
| `%LOCALAPPDATA%\MeetingCopilot\settings.json` | ayarlar |
| `%LOCALAPPDATA%\MeetingCopilot\usage.json` | harcama kaydı (aylık ve toplam) |
| `%LOCALAPPDATA%\MeetingCopilot\cuda\` | Ayarlar'dan indirilen GPU kütüphaneleri |

**Döküm dosyası** (`meeting_YYYY-MM-DD_HH-MM-SS.md`), her açılışta yeni bir dosya:

```markdown
# Meeting transcript — 2026-12-10 14:00

**[14:02:11] Them (English):** Could you summarize your proposal?

> _tr:_ Önerinizi özetler misiniz?

**[14:02:15] Me (English):** Sure, the project is on track for the next release.
```

Çeviriler `> _tr:_` satırlarıyla eklenir. Paralel çalıştığı için bazen bir sonraki cümleden sonra gelebilir.

### settings.json'da elle değiştirilebilecek ayarlar

Program kapalıyken düzenleyin. Kapanışta pencere konumu gibi ayarlar yeniden yazılır.

| Ayar | Varsayılan | Açıklama |
|---|---|---|
| `silence_ms` | `600` | Cümle sonu sayılan sessizlik. Düşürmek gecikmeyi azaltır ama cümleleri böler. |
| `min_rms` | `0.004` | Bunun altındaki ses sessizlik sayılır. Gürültülü ortamda artırın (ör. 0.008). |
| `max_utterance_s` | `12` | Aralıksız konuşmanın en fazla kaç saniyede bir bölüneceği. |
| `answer_minutes` | `3` | Cevap önerisi için gönderilen döküm süresi (dakika). |
| `model` / `cpu_model` | `large-v3-turbo` / `small` | Whisper modeli (GPU / CPU). |
| `output_device` / `input_device` | boş | Belirli bir hoparlör ya da mikrofon adı (bir kısmı yeterli). Boş = varsayılan aygıt. |
| `data_dir` | `Belgeler\MeetingCopilot` | Döküm, model ve günlük klasörü. |

---

## Komut satırı

Parametreler `run.bat` ile kullanılır. Kısayoldan açılan program parametresiz çalışır.
PowerShell'de komutun başına `.\` koyun, cmd'de gerekmez. Parametreler sadece o çalıştırma için
geçerlidir, ayarlara kaydedilmez. Kalıcı değişiklik için uygulama içindeki düğmeleri ya da `settings.json` dosyasını kullanın.

| Parametre | Değerler | Ne yapar |
|---|---|---|
| `--help`, `-h` | — | Bütün parametreleri listeler ve çıkar. |
| `--language` | `auto`, `en`, `tr`, `de`, `fr`, `es`, `it`, `pt`, `nl`, `ru`, `ar`, `zh`, `ja`, `ko` | Konuşulan dili sabitler. Varsayılan: kayıtlı seçim. |
| `--no-mic` | — | Mikrofonu kapalı başlatır (sadece karşı taraf). Çalışırken **Me** ile açılabilir. |
| `--no-system` | — | Sistem sesini dinlemez (sadece mikrofon). |
| `--model` | `large-v3-turbo`, `large-v3`, `medium`, `small`, `base`, `tiny` | Whisper modeli. Büyük modeller daha doğru ama daha yavaş. İlk kullanımda indirilir. |
| `--device` | `auto`, `cuda`, `cpu` | Whisper'ın çalışacağı yer. `auto`: GPU varsa GPU. |
| `--file` | dosya yolu | Canlı ses yerine bir ses dosyasını gerçek zamanlı çalar (test için). WAV doğrudan okunur, mp3/m4a için ffmpeg gerekir. |
| `--speed` | sayı (varsayılan `1.0`) | `--file` oynatma hızı. Örneğin `2` iki kat hızlı çalar. |
| `--demo` | — | Claude'a istek göndermeden çeviri ve cevap önerisinin yerini gösterir (ücretsiz). |
| `--check` | — | Sistem kontrolü: GPU, ses aygıtları, model, API anahtarı, klasörler. `--file` ile birlikte modelin hızını ölçer. Pencere açmaz. |
| `--list-devices` | — | Ses aygıtlarını listeler ve çıkar. |
| `--version` | — | Sürümü gösterir ve çıkar. |
| `--debug` | — | Günlük dosyasına daha ayrıntılı bilgi yazar. |

**Örnekler:**

```powershell
.\run.bat --help                         # bütün parametreler
.\run.bat                                # normal başlatma (sistem sesi + mikrofon)
.\run.bat --language en --no-mic         # İngilizce toplantı, sadece karşı taraf
.\run.bat --demo                         # kredi yüklemeden çeviri ve öneri yerleşimini dene
.\run.bat --file ornek.wav --speed 2     # bir kaydı 2 kat hızlı oynatarak test et
.\run.bat --model medium --device cuda   # daha hafif model ile GPU'da çalıştır
.\run.bat --device cpu                   # GPU sorunlarında işlemcide çalıştır (cpu_model kullanılır)
.\run.bat --check                        # kurulum kontrolü
.\run.bat --check --file ornek.wav       # modelin hızını ve çıktısını gör
.\run.bat --list-devices                 # hoparlör ve mikrofon adlarını gör
.\run.bat --debug                        # sorun bildirirken ayrıntılı günlük
```

Parametreler birlikte kullanılabilir. `--device cpu` seçilince `--model` yerine ayarlardaki `cpu_model` (varsayılan `small`) kullanılır.

---

## Sorun giderme

| Belirti | Çözüm |
|---|---|
| `CUDA devices: 0` ya da model `CPU` ile açılıyor | NVIDIA sürücüsünü güncelleyin, `setup.bat`'ı yeniden çalıştırın (Setup.exe: ⚙ → GPU acceleration). |
| “captions run on the CPU … GPU libraries are not installed” uyarısı | NVIDIA kartınız var ama GPU kütüphaneleri eksik; altyazı CPU'da küçük modelle çalışmaya devam eder. Setup.exe: ⚙ → **GPU acceleration → Download GPU libraries**, ardından **Restart now**. Geliştirici kurulumu: `.venv\Scripts\pip install -r requirements-gpu.txt`. |
| Hiç metin gelmiyor | ⚙ → **Audio devices** bölümünde toplantı sesinin çıktığı hoparlörü ya da kulaklığı seçin. |
| **Me** yazılmıyor | **Me** düğmesinin mavi olduğundan emin olun. ⚙ → **Audio devices** bölümünde doğru mikrofonu seçin. Mikrofon sesi çok düşükse `settings.json` içinde `min_rms` değerini azaltın (ör. 0.002). |
| Karşı tarafın sözleri "Me" olarak da yazılıyor | Hoparlör sesi mikrofona giriyor. Kulaklık kullanın ya da **Me**'yi kapatın. |
| Sessizlikte uydurma cümleler | `min_rms` değerini artırın (ör. 0.008). |
| Çeviri gelmiyor | Çeviri dili "No translation" mı? API anahtarı girildi mi? Konuşma zaten çeviri dilinde mi? Harcama limiti doldu mu? Durum satırına bakın. |
| "Invalid API key" / "credit balance too low" | ⚙ içinde anahtarı kontrol edin ya da kredi yükleyin. Anahtarı kaydedince çeviri yeniden başlar. |
| Öneriler genel ve yüzeysel | Bağlam dosyası ekleyin, doğru profili seçin, toplantı notu yazın. |
| Kısayollar çalışmıyor | Başka bir program aynı kombinasyonu kullanıyor olabilir. Hotkeys'ten değiştirin. |
| Pencere ekran paylaşımında görünüyor | ⚙ → Privacy seçeneğini açın. Windows 10 2004 veya sonrası gerekir. |

Sorun bildirmek için ⚙ → **About → Report a bug** kullanın ve kopyalanan sistem bilgisini kayda yapıştırın.
Gerekirse `Belgeler\MeetingCopilot\logs\app.log` dosyasını da ekleyin (⚙ → About → **Open log folder**). Altyazı metni içerebileceği için önce göz atın.

---

## Gizlilik

- **Start**'a basmadan hiçbir ses alınmaz. Ses yalnızca bu bilgisayarda işlenir, hiçbir yere gönderilmez.
- Claude'a sadece metin gider: çeviri için kesinleşen cümleler ve önceki birkaç cümle, cevap önerisi için
  son birkaç dakikanın dökümü, seçili bağlam dosyaları ve sözlük.
- API anahtarı Windows Kimlik Bilgisi Yöneticisi'nde saklanır, düz dosyaya yazılmaz.
- Telemetri yoktur. Meeting Copilot yalnızca Anthropic'e (çeviri veya cevap önerisi açıkken) ve GitHub'a
  (sadece **Check for updates** düğmesine basınca) bağlanır.
- Toplantı dökümü tutuyorsanız katılımcıları bilgilendirmeniz önerilir.

---

## Geliştirici notları

### Testler

```powershell
.venv\Scripts\pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest
```

Testler model veya API çağrısı gerektirmez. Sahte model, sahte Claude istemcisi ve sentetik ses kullanılır.

### Mimari

```
app/
├── audio/capture.py      WASAPI loopback + mikrofon, dosya kaynağı
├── asr/segmenter.py      WebRTC VAD → ara/kesin cümle istekleri
├── asr/transcriber.py    faster-whisper işçisi
├── ai/translator.py      Claude ile çeviri (bağlam + sözlük, paralel)
├── ai/assistant.py       cevap önerisi (akışlı, 1 saat önbellekli bağlam)
├── ai/context.py         bağlam dosyaları ve profiller (md/txt/pdf/docx)
├── ai/claude.py          fiyatlar, maliyet ve harcama kaydı, hata sınıflandırma
├── ai/keys.py            API anahtarı (Windows Kimlik Bilgisi Yöneticisi)
├── session.py            hepsini birbirine bağlayan oturum, harcama limitleri
├── ui/overlay.py         ana pencere (sol: altyazı + çeviri, sağ: cevap)
├── ui/settings_dialog.py ayarlar
├── ui/hotkeys.py         global kısayollar ve Hotkeys penceresi
├── ui/wizard.py          ilk açılış sihirbazı
├── ui/tray.py            tepsi simgesi
├── ui/winutil.py         ekran paylaşımında gizleme, pencereyi öne getirme
├── ui/wheelguard.py      fare tekerleği menüleri ve sayı kutularını değiştirmez
├── ui/transcript_view.py canlı altyazı: seçme ve kopyalama
├── ui/answer_format.py  öneri paneli: söylenecekler ve notlar
├── about.py              güncelleme kontrolü ve hata bildirimi için sistem bilgisi
├── cleanup.py            kaldırırken kişisel verileri isteğe bağlı silme
├── gpu_setup.py          GPU kütüphanelerini uygulama içinden indirme
└── paths.py              paketli/geliştirme modu yolları
packaging/                PyInstaller tanımı, Inno Setup betiği, GitHub Actions iş akışı
```

### Yeni sürüm yayımlama

1. `CHANGELOG.md` dosyasının en üstüne yeni sürüm için bir bölüm ekleyin (ör. `## [0.5.0] - 2027-02-01`).
2. Aynı numarayı `app/__init__.py` dosyasına yazın (`__version__ = "0.5.0"`).
3. Commit edip gönderin, ardından o numarayla bir etiket gönderin:
   ```powershell
   git tag v0.5.0
   git push origin v0.5.0
   ```
GitHub Actions etiketin `__version__` ile aynı olduğunu kontrol eder, testleri çalıştırır,
`MeetingCopilot-Setup-0.5.0.exe` dosyasını derler ve notları `CHANGELOG.md`'den alınan bir Release yayımlar.
Kurulu kopyalar güncellemeyi **Check for updates** ile görür.

### Yol haritası

1. ~~Canlı altyazı~~ ✔
2. ~~Çeviri~~ ✔
3. ~~Cevap önerisi, bağlam dosyaları, kısayollar, harcama limitleri~~ ✔
4. ~~Ana pencerede profil seçimi, ilk açılış sihirbazı, tepsi simgesi, Setup.exe~~ ✔
5. Otomatik soru algılama, toplantı sonu özeti, başka yapay zekâ sağlayıcıları (OpenAI uyumlu, Gemini), kod imzalama sertifikası

---

## Lisans

Meeting Copilot özgür ve açık kaynaklı bir yazılımdır,
**[GNU Genel Kamu Lisansı v3.0 (GPL v3)](LICENSE)** ile lisanslanmıştır. Kullanabilir, inceleyebilir,
paylaşabilir ve değiştirebilirsiniz. Değiştirilmiş bir sürümü dağıtırsanız, o sürüm de kaynak koduyla birlikte
GPL v3 altında yayımlanmalıdır.

Üçüncü taraf bileşenler kendi lisanslarına tabidir, bkz. [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

© 2026 Meeting Copilot contributors · <https://github.com/karakasmf/meeting-copilot>
