# API koleksiyonları (CRM-60)

CRM API'sini gateway üzerinden uçtan uca sınayan
[api-test-platform](https://github.com/mehdi2-dev/api-test-platform) koleksiyonları. Dosyalar
platformun dışa aktarma biçimindedir (`api-test-platform/collection`): platform arayüzünden
**Koleksiyonlar → İçe aktar** ile yüklenip orada da çalıştırılabilir.

| Dosya | Ne sınar | Hata olursa |
|---|---|---|
| `01-giris-ve-oturum.json` | Giriş, token aktarımı, `auth/me`; hatalı parola, token yok/bozuk (401), yetkisiz uç (403); problem cevabında `code` ve `correlation_id` | Devam eder |
| `02-lead-teklif-satis.json` | Lead → iletişim → nitelikli → müşteri; %25 indirimli teklif (tutarlar), eşik (%15) üstü olduğu için yönetici onayına düşer; temsilci onaylayamaz (403), onaysız satış (409), yönetici onayı, satış, ikinci satış (409), geçmiş tarihli teklif (422) | Durur (`stop_on_failure`) |
| `03-negatif-senaryolar.json` | Doğrulama (422), mükerrer lead (409), başka ekibin lead'i (404, varlığı sızdırılmaz), nitelikli olmayan lead dönüştürme (409), olmayan kayıtlar (404) | Devam eder |

Her koleksiyon kendi verisini `{{$uuid}}`/`{{$timestamp}}` ile benzersiz üretir; tekrar
çalıştırılabilir. Demo verisi (`seed-demo`) yüklü olmalıdır.

## Çalıştırma

api-test-platform bu klasörün yanında (`../api-test-platform`) ve bağımlılıkları kurulu olmalı:

```bash
(cd ../api-test-platform/backend && uv venv && uv pip install -r requirements.txt)
tests/api-collections/run.sh                         # tüm koleksiyonlar
tests/api-collections/run.sh 02-lead-teklif-satis.json
```

Parola `.env`'deki `SEED_PASSWORD`'dan okunur ve çıktıda `********` görünür. JUnit raporları
`tests/api-collections/reports/` altına yazılır. Ayarlar (`ATP_DIR`, `BASE_URL`, `REPORT_DIR`)
`run.sh` başında açıklanmıştır.

Değişkenler: `base_url`, `password` (gizli), `rep_email` (Ayşe Yılmaz, Kurumsal Projeler),
`manager_email` (Can Demir, aynı ekibin yöneticisi), `other_rep_email` (Burak Öztürk, başka ekip).

CI'da `.github/workflows/e2e.yml` compose'u kaldırır, demo verisini yükler ve bu betiği çalıştırır;
raporlar iş çıktısı (artifact) olarak eklenir.
