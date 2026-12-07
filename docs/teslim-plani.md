# Teslim planı (4–7 Aralık 2026)

Teslim: **Pazartesi 7 Aralık**. Her modül aynı düzende incelenir:

1. Ne yapıyor, iş kuralları neler?
2. Arayüzde ya da Swagger'da adım adım canlı deneme
3. Hangi testler kanıtlıyor (birim, entegrasyon, e2e, koleksiyon)?
4. Bulunan eksikler aşağıdaki **Bulgular** listesine yazılır

## Cuma 4 Aralık: CRM çekirdek modülleri

- [x] Kimlik ve yetki: giriş, token yenileme, roller, ekipler, kayıt görünürlüğü
- [ ] Lead ve müşteri: durum makinesi, mükerrer kontrolü, atama, dönüştürme
- [ ] Katalog, teklif ve satış: versiyonlu teklif, indirim eşiği ve onay, satış, stok
- [ ] Görevler ve aktiviteler: ilk arama görevi, devir, gecikme bildirimi, görüşme ve notlar
- [ ] 2 Aralık raporundaki manuel denemeler (modüllerle birlikte)

## Cumartesi 5 Aralık: servisler, altyapı ve süreç

- [ ] Bildirim servisi: event'ten bildirim, e-posta, WebSocket
- [ ] PDF servisi: taslak ve nihai belge, önizleme (RPC), yetkili indirme
- [ ] Raporlama servisi: rapor talebi, projeksiyonlar, Excel
- [ ] Gateway, Graylog ve correlation ID ile iz sürme
- [ ] RabbitMQ: outbox, retry, DLQ, kesinti senaryosu (canlı)
- [ ] Süreç: analiz ve gereksinimler → ADR'ler → Jira epikleri
- [ ] Süreç: dal, PR ve CI düzeni
- [x] Test piramidi ve kabul kriterleri izlenebilirliği (AC-01…AC-09): teslim/README.md §5
- [ ] Bulguların düzeltilmesi

## Pazar 6 Aralık: teslim hazırlığı (CRM-62)

- [x] Teslim dokümanları: kurulum, mimari özet, demo senaryosu, bilinen kısıtlar ([teslim/README.md](teslim/README.md)); isimli adresler (CRM-69)
- [x] Sıfırdan kurulum provası (temiz klon: `.env`, anahtarlar, compose, seed, testler): 7 Aralık, koleksiyonlar 34/34, e2e 213/213
- [ ] Demo provası
- [ ] Son düzeltmeler, CRM-62 ve CRM-10 epiğinin kapanışı

## Pazartesi 7 Aralık

- [ ] Teslim

## Bulgular

| # | Modül | Bulgu | Önem | Durum |
|---|---|---|---|---|
| 1 | Kimlik / demo verisi | Yerel veritabanı, lead seed'i eklenmeden (1 Aralık) kurulmuş: demo lead'leri (Kaya Unlu, Grand Otel Kapadokya, Uçar Restoran) yok, Burak'ın hiç kaydı yok. Temiz kurulumda var (CI doğruluyor). | Bilgi | Çözüldü: 7 Aralık temiz kurulumda demo lead'leri var |
| 2 | Test / raporlama | E2E rapor testi bilgisayarın yerel tarihini gönderiyordu; rapor tarihleri İstanbul günü olduğundan CI'da (UTC) 21:00–24:00 arası boş rapor dönüp test kalıyordu. | Orta | Çözüldü (PR #18) |
| 3 | Gateway | Yerel arayüzler port numaralarıyla karışıyordu. | Düşük | Çözüldü: isimli adresler (CRM-69) |
