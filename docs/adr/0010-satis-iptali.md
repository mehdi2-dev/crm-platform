# ADR-0010: Satış iptali kuralları

- **Durum:** Kabul edildi (2026-12-01)
- **Tarih:** 2026-11-30
- **İlgili:** FR-25, BR-17

## Bağlam
Belge satış iptalini ve iptalde stok iadesini istiyor; kimin, ne zamana kadar, kısmen mi iptal edebileceğini tanımlamıyor.

## Karar
- Yalnızca **tam iptal**; kısmi iptal/iade yok.
- Satıştan sonraki **30 gün** içinde temsilci (kendi satışı) iptal edebilir; sonrasında yalnızca manager (ekibi) ve admin (`sales.cancel_late`). Gerekçe zorunlu.
- İptal tek transaction'da: satış satırı `FOR UPDATE`, fiziksel ürünler `id` sırasıyla kilitlenir, stok artırılır (`stock_movements.cancel_return`), satış `cancelled`, audit ve **`SaleCancelled`** outbox kaydı (belgeye ek, EK-01).
- Teklif `converted` kalır; aynı tekliften yeni satış açılmaz.

## Gerekçe
- Tam iptal stok ve tutar hesaplarını basit ve doğrulanabilir tutar; kısmi iade ayrı bir "iade" süreci gerektirir.
- Süre sınırı, eski satışların temsilci tarafından geri alınıp performans metriklerinin bozulmasını engeller; yönetici her zaman müdahale edebilir.
- `SaleCancelled` olmadan Reporting ciroyu ve dönüşüm oranını yanlış raporlar.

## Sonuçlar
- (+) Basit durum modeli (`completed → cancelled`).
- (−) Kısmi iade gerekirse iptal + yeni teklif/satış yapılmalı.
- (−) 30 gün sabit; ayarlanabilir olması istenirse `system_settings`'e taşınabilir.

## Değerlendirilen alternatifler
- **Kısmi iptal:** satış kalemi bazında durum, kısmi stok iadesi, kısmi tutar; kapsamı belirgin şekilde büyütür.
- **Süresiz temsilci iptali:** metrik manipülasyonuna açık.
- **İptal sonrası teklifi tekrar satılabilir yapmak:** `sales.quote_id UNIQUE` savunmasını zayıflatır.
