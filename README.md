# eBay → CJdropshipping (Telegram Onaylı) Bot

Public GitHub repo + **GitHub Actions cron (`*/15 * * * *`)** ile **0 sunucu maliyetiyle** çalışan, Telegram onay butonlu eBay → CJdropshipping sipariş otomasyon iskeleti.

## Güvenlik Tasarımı (Public Repo İçin)
- Tüm API anahtarları ve token'lar yalnızca **GitHub Secrets** içinde tutulur.
- Loglarda müşteri adı/adresi **asla yazılmaz**; sipariş ID'leri maskelenir (`TES***001`).
- Durum dosyası (`ebay_cj_bot_state.json`) public repo yerine **Private GitHub Gist** üzerinde saklanır (lokalde `.gitignore` içindeki `state.json` kullanılır).
- Varsayılan olarak `DRY_RUN=true` ve `ALLOW_CJ_ORDER_SUBMIT=false` gelir; istemeden gerçek sipariş/ödeme gitmez.

## Nasıl Çalışır?
Her 15 dakikada bir:
1. Telegram'daki **`✅ Onayla & CJ'ye Gönder` / `❌ Atla`** tıklamalarını (`getUpdates`) okur.
2. Onaylanan siparişleri (ve `ALLOW_CJ_ORDER_SUBMIT=true` ise) **CJ Open API** üzerinden oluşturur.
3. **eBay Fulfillment API**'den yeni (`NOT_STARTED`) siparişleri çeker, CJ'den güncel maliyet + tahmini net kârı hesaplar ve Telegram'a butonlu onay mesajı gönderir.
4. CJ'de takip numarası oluşan siparişlerin tracking bilgisini **eBay'e yükler**.

## Hızlı Lokal Test (Anahtar Girmeden)
```bash
pip install -r requirements.txt
# Windows PowerShell
$env:DRY_RUN="true"
python -m src.bot
```
Örnek bir `PACKING-CUBE-6-GRAY` siparişi simüle edilip konsola basılır ve lokal `state.json` oluşur.

## GitHub Secrets Listesi
Repo ayarlarından (`Settings → Secrets and variables → Actions`):

**Secrets:**
- `TELEGRAM_BOT_TOKEN` — `@BotFather` token
- `TELEGRAM_CHAT_ID` — Kendi Telegram sayısal chat ID'n
- `CJ_API_KEY` — `My CJ → Authorization → API`
- `EBAY_CLIENT_ID` — eBay Developer Production App ID
- `EBAY_CLIENT_SECRET` — eBay Developer Production Cert ID
- `EBAY_REFRESH_TOKEN` — `sell.fulfillment` scope'lu user refresh token
- `STATE_GIST_ID` — Oluşturacağın **private** GitHub Gist'in ID'si
- `STATE_GIST_TOKEN` — Sadece `gist` yetkili fine-grained/classic PAT

**Variables (Repo → Variables):**
- `DRY_RUN` — İlk kurulumda `true`, her şey doğrulandıktan sonra `false`
- `ALLOW_CJ_ORDER_SUBMIT` — İlk başta `false`, tam API gönderimini açınca `true`
- `EBAY_ENV` — `production` (test için `sandbox`)

## Önemli Not
Canlıya geçmeden önce `config.yaml` içindeki her ürün için **`cj_vid`** (CJdropshipping varyant ID) alanını doldurmayı unutmayın.
