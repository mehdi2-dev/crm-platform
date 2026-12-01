# ADR-0009: Eş zamanlı satış ve stok tutarlılığı

- **Durum:** Kabul edildi (2026-12-01)
- **Tarih:** 2026-11-30
- **İlgili:** FR-23, FR-24, BR-13…BR-16, BR-18, AC-03

## Bağlam
Aynı teklif eş zamanlı iki kez satışa dönüştürülürse tek satış oluşmalı; stok yetersizse satış tamamlanmamalı; eş zamanlı satışlarda stok negatif olmamalı.

## Karar
Satış tek DB transaction'ında, şu savunma katmanlarıyla yapılır ([is-kurallari §5](../analiz/is-kurallari.md#5-satış-kuralları)):
1. **Teklif satırı `SELECT ... FOR UPDATE`**: aynı teklif için ikinci istek birincinin commit'ini bekler, sonra `converted` görür → 409.
2. **Fiziksel ürün satırları `id` sırasıyla `FOR UPDATE`**: stok kontrolü ve düşümü kilit altında; sabit sıra deadlock'u önler.
3. **`CHECK (stock >= 0)`**: uygulama hatasına karşı son DB güvencesi.
4. **`sales.quote_id UNIQUE`**: herhangi bir yoldan ikinci satış eklenmeye çalışılırsa IntegrityError → 409 `quote_already_converted`.
5. **Redis lock (`lock:sale:quote:{id}`, 10 sn)**: yalnızca opsiyonel ön filtre; çift tıklamada ikinci isteği DB'ye gitmeden 409 `sale_in_progress` ile döndürür. Redis erişilemezse **fail-open** (akış DB kilitleriyle devam eder).
- Süre kontrolü satış anında da yapılır (scheduler'ı beklemeden); süresi dolmuşsa versiyon `expired` yapılır ve 409 döner.

## Gerekçe
- Doğruluk yalnızca veritabanına dayanır (kilit + constraint); Redis'in yokluğu veya kilit süresinin dolması tutarlılığı bozamaz.
- Satır kilitleri yalnızca ilgili ürünleri kilitler; farklı ürünlerin satışları paralel ilerler.
- İyimser kilit (version kolonu) yerine kötümser kilit seçildi: çakışma halinde kullanıcıya anlamlı hata (stok yetersiz/zaten satıldı) verilir, tekrar deneme mantığı gerekmez.

## Sonuçlar
- (+) AC-03 gerçek PostgreSQL üzerinde iki paralel bağlantıyla test edilebilir.
- (−) Popüler bir ürünün satışları o ürün satırında serileşir (bu ölçekte önemsiz).
- (−) SQLite gibi `FOR UPDATE` desteklemeyen ortamlarda test edilemez; integration testleri gerçek PostgreSQL kullanır ([ADR-0020](0020-test-stratejisi.md)).

## Değerlendirilen alternatifler
- **Yalnızca Redis dağıtık kilit:** kilit süresi dolarsa veya Redis düşerse çift satış/negatif stok mümkün.
- **`UPDATE products SET stock = stock - n WHERE stock >= n` (atomik koşullu güncelleme):** tek ürün için yeterli ama çok kalemli satışta "hepsi ya da hiçbiri" kontrolü ve anlamlı hata üretmek için yine kilit gerekir; ek güvence olarak CHECK zaten var.
- **SERIALIZABLE izolasyon:** doğru ama serialization hatalarında tekrar deneme mantığı gerektirir.
