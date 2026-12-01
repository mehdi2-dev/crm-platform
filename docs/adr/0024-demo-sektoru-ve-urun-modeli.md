# ADR-0024: Demo sektörü ve sektörden bağımsız ürün modeli

- **Durum:** Kabul edildi (2026-12-01)
- **Tarih:** 2026-11-30
- **İlgili:** FR-13…FR-16, NFR-32

## Bağlam
Belge "bir ürün veya hizmet satışı yapan firma" diyor, sektör belirtmiyor. Demo ve testlerde anlamlı veri gerekiyor; bazı kalemler (kurulum, bakım) stoklu değildir.

## Karar
- Domain ve şema sektörden bağımsızdır; sektör yalnızca **seed verisinde**, doküman örneklerinde ve demo senaryosunda geçer.
- Demo sektörü: **endüstriyel mutfak ekipmanları tedarikçisi** — kategoriler: fırınlar, hamur makineleri, soğutma, pişirme, vitrin/teşhir, hizmetler (kurulum, bakım sözleşmesi, eğitim); müşteriler pastane, kafe, otel, restoran. Seed: admin, iki ekip ("Kurumsal Projeler", "Bayi ve KOBİ Satış"), yöneticiler ve temsilciler.
- Ürüne **`type`** alanı eklenir: `physical` (stoklu) / `service` (stoksuz). Stok kontrolü, düşümü ve iadesi yalnızca `physical` için yapılır; `CHECK` ile `service` ürünlerde `stock IS NULL` (belgeye ek, EK-10).
- Miktarlar tam sayıdır.

## Gerekçe
- Hem stoklu ürün hem hizmet içeren bir sektör, stok kurallarını ve stoksuz kalemleri birlikte göstermeye uygundur; yüksek tutarlı ekipman indirim/onay senaryolarını doğal kılar.
- Sektörün koda sızmaması sistemin genel CRM olarak kalmasını sağlar.

## Sonuçlar
- (+) Gerçekçi demo: "fırın + kurulum hizmeti" teklifinde stok yalnızca fırından düşer.
- (−) Ondalık miktar (kg, metre) desteklenmez; gerekirse miktar tipi genişletilir.

## Değerlendirilen alternatifler
- **Tür alanı olmadan stok 0/NULL ile hizmet temsili:** kural belirsizleşir, hizmet satışı "stok yetersiz" hatası verebilir.
- **Sektöre özel alanlar (kapasite, enerji tipi):** sistemi tek sektöre bağlar.
