# ADR-0008: İndirim eşiği ve yönetici onayı

- **Durum:** Kabul edildi (2026-12-01)
- **Tarih:** 2026-11-30
- **İlgili:** FR-18, FR-20, BR-08, BR-09

## Bağlam
Teklifte birden fazla ürün ve indirim olabilir; "belirlenen indirim sınırı" aşılınca yönetici onayı gerekir. Sınırın birimi, kapsamı ve kim tarafından onaylanacağı belgede yok.

## Karar
- İndirim iki seviyededir: kalem indirimi (`quote_lines.discount_rate`) ve genel indirim (`quote_versions.header_discount_rate`, her kaleme çarpımsal uygulanır).
- **Tek eşik**, teklifin **efektif indirim yüzdesine** uygulanır: `discount_total / subtotal × 100` (KDV hariç, kalem indirimleri dahil).
- Eşik `system_settings.discount_approval_threshold` (varsayılan **%15**), admin tarafından değiştirilebilir. Submit anındaki eşik versiyona yazılır.
- `submit`: efektif indirim ≤ eşik → otomatik `approved`; > eşik → `pending_approval` + `QuoteApprovalRequested`.
- Onay/ret: teklif sahibinin **ekip yöneticisi** veya **admin**; kimse kendi teklifini onaylayamaz; ret gerekçesi zorunlu.

## Gerekçe
- Efektif yüzde, kalem ve genel indirimlerin birlikte kullanılmasında eşiğin dolanılmasını engeller (ör. her kalemde düşük, toplamda yüksek indirim).
- Tek ve ayarlanabilir eşik ihtiyacı karşılar; kod değişikliği gerektirmez.
- Karar anındaki eşiğin saklanması onay kararını sonradan denetlenebilir kılar.

## Sonuçlar
- (+) Basit, açıklanabilir kural; unit testle tamamen doğrulanabilir.
- (−) Kategori/ürün bazlı farklı eşik yok (ör. hizmetlerde daha yüksek indirim); ihtiyaç halinde `system_settings`'e kural tablosu eklenebilir.
- (−) Tutar bazlı (ör. 100.000 TRY üzeri) onay kuralı yok.

## Değerlendirilen alternatifler
- **Kalem bazlı eşik:** genel indirimle dolanılabilir.
- **Rol/ekip bazlı farklı eşikler:** esnek ama belge tek "belirlenen sınır" diyor; tek global eşik kararlaştırıldı (onay paketi §6, karar 1).
- **Her teklifin onaydan geçmesi:** yöneticiye gereksiz yük; belge yalnızca sınır aşımında onay istiyor.
