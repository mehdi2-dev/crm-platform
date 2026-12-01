# ADR-0015: Dosya indirme ve API gateway

- **Durum:** Kabul edildi (2026-12-01)
- **Tarih:** 2026-11-30
- **İlgili:** FR-22, FR-33, AC-02, NFR-08

## Bağlam
PDF ve Excel dosyaları yardımcı servislerde üretilir; kullanıcı bunları indirmeli ama yalnızca yetkili olduğu belgeleri. WebSocket de Notification Service'tedir. Tarayıcının birden fazla origin'e konuşması CORS ve cookie sorunları doğurur.

## Karar
- **nginx gateway** tek origin sağlar (belgeye ek, EK-03): `/api/v1/notifications` ve `/ws` → Notification, `/api/` → CRM, `/files/pdf/` → PDF, `/files/reports/` → Reporting, `/` → frontend.
- PDF ve rapor indirmeyi ilgili servis kendisi sunar: JWT'yi **public key** ile doğrular, **kendi kaydındaki** `owner_id`/`team_id` snapshot'ı ile görünürlük kuralını uygular. Kayıt yok veya kapsam dışı → aynı 404.
- Dosyalar Docker volume'da (`pdf_files`, `report_files`); erişim `FileStorage` portu arkasındadır (ileride S3/MinIO adaptörü).
- Token URL'de taşınmaz; SPA `fetch` + `Authorization` header'ıyla indirip blob olarak kaydeder.
- Gateway correlation ID üretir ve güvenlik header'larını ekler.
- **Önizleme istisnası:** teklif PDF önizlemesinin baytları CRM üzerinden döner (`POST /api/v1/quotes/{id}/versions/{version_no}/preview`, en fazla 5 MB, saklanmaz; [ADR-0026](0026-teklif-pdf-onizleme-rpc.md)). Kalıcı PDF'ler eskisi gibi PDF Service'ten (`/files/pdf/`) indirilir.

## Gerekçe
- Kalıcı dosya baytları CRM üzerinden proxy'lenmez; CRM'in kritik akışlarda yardımcı servise senkron bağımlılığı olmaz. Önizleme geçici, küçük ve saklanmayan bir yanıttır; yetkisi CRM'de verildiği için CRM üzerinden döner.
- Yetki snapshot'ı event'ten geldiği için servis CRM'e sormadan karar verir.
- Tek origin CORS'u ortadan kaldırır ve refresh cookie'yi `SameSite=Strict` ile kullanmayı mümkün kılar.

## Sonuçlar
- (+) Yardımcı servis kapalıyken yalnızca indirme etkilenir, CRM işlemleri etkilenmez.
- (−) Gateway yönlendirme kuralları API sözleşmesinin parçası olur; değişiklikler dokümante edilmelidir.
- (−) Snapshot yetkisi eskiyebilir (bkz. [ADR-0003](0003-veri-sahipligi-ve-veritabani-ayrimi.md)).

## Değerlendirilen alternatifler
- **CRM'in dosyayı yardımcı servisten çekip proxy'lemesi:** senkron bağımlılık ve çift trafik.
- **İmzalı, süreli URL (presigned):** iyi bir seçenek; ancak üretim için CRM'in servis kaydını bilmesi gerekir. S3'e geçilirse yeniden değerlendirilir.
- **Token'ı query string'de göndermek:** loglara ve geçmişe sızar.
