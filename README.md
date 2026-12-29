# PanoKasa — Akıllı Pano, Kod & Ekran Görüntüsü Hafızası (Windows `.exe`)

Gün içinde `Ctrl + C` veya `Win + Shift + S` ile kopyaladığın her kod parçasını, linki, renk kodunu ve ekran görüntüsünü yakalayan, **Windows yerleşik OCR** ile görsellerin içindeki yazıyı bile aratabilen Spotlight tarzı masaüstü pano yöneticisi.

## Öne Çıkan Özellikler

- **Global Kısayol (`Alt + S` — Özelleştirilebilir):** Hangi uygulamada olursan ol belirlediğin kısayolla açılır; `Enter` ile seçtiğin öğeyi doğrudan önceki aktif pencereye otomatik yapıştırır (`SendInput` / `keybd_event`). Ayarlardan tek tuş kaydıyla kısayolu değiştirebilirsin.
- **Akıllı Tür Tanıma:** Python/JS/SQL/HTML/JSON kodlarını, HEX/RGB renkleri (yanında gerçek renk kutucuğu ile), URL'leri ve kaynak uygulama adını (`Code.exe`, `chrome.exe` vb.) otomatik kaydeder.
- **Ekran Görüntüsü + Görsel İçi OCR Arama:** `Win + Shift + S` görsellerini SQLite FTS5 indeksine ekler ve Windows `Windows.Media.Ocr` motoruyla resmin içindeki metni okuyarak aramanı sağlar.
- **Gizlilik Kalkanı:** API anahtarı (`AIza...`, `sk-...`), JWT ve TR IBAN metinlerini otomatik tespit edip önizlemede maskeler; dilersen hiç kaydetmeme seçeneği sunar.
- **Tek Tıkla Dönüştür & Sabitle:** JSON Güzelleştir, Tek Satır, BÜYÜK/küçük harf, URL Decode, Base64 Decode ve sık kullanılanları en üste sabitleme.

## Çalıştırma & `.exe` Derleme

```bash
python app.py
python -m unittest discover -s tests
pyinstaller --noconfirm --onefile --windowed --name PanoKasa --icon assets/icon.ico --add-data "ui;ui" --add-data "assets;assets" app.py
```

## Canlı Vitrin & İndirme

- Portfolyo: [ardakaya.tr](https://ardakaya.tr/)
