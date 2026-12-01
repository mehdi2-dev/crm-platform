# CRM Platformu – Backlog ve Takvim

> Teslim: **Pazartesi, 7 Aralık 2026**. 10 epik, 58 iş (Jira: CRM-1 … CRM-65; 56–58 Jira'ya eklenecek). Her işin son tarihi takvimdeki gününe göre verilmiştir.
> 53–55 numaralı işler değerlendiricinin "sync/async kuyruk ve mikroservis" notu üzerine eklendi (Jira etiketi `sync-iletisim`).
> Sıralama, araştırma raporundaki bulgulara göre düzenlendi: analiz ve onay önce; outbox, consumer ve scheduler altyapısı iş modüllerinden önce.
> Mimari 01.12'de onaylandı. 56–58 numaralı işler onaylayıcının uç durum notlarından geldi.

**Çalışma şekli (onaylayıcının isteği):** modül modül ilerlenir, hepsine birden başlanmaz. Sıra: (1) mimari iskelet ve altyapı (Epik 2–3), (2) kimlik ve giriş (Epik 4), (3) lead ve müşteri, (4) ürün, teklif, satış, (5) görevler, (6) yardımcı servisler, (7) frontend. Her modül kendi branch'i ve PR'ı ile biter. Modül testleri geçmeden ve gözden geçirilmeden bir sonrakine başlanmaz.

| Gün | Tarih | Odak |
|---|---|---|
| 1 | Pzt 30.11 | Analiz ve mimari tasarım → onay |
| 2 | Sal 01.12 | Altyapı, iskelet, mesajlaşma altyapısı, seed |
| 3 | Çar 02.12 | Kimlik, yetki, denetim; lead ve müşteri |
| 4 | Per 03.12 | Ürün, teklif, satış; görevler |
| 5 | Cum 04.12 | Bildirim, PDF ve raporlama servisleri; gateway |
| 6 | Cmt 05.12 | Frontend; gözlemlenebilirlik; API test koleksiyonları |
| 7 | Paz 06.12 | Uçtan uca ve kesinti testleri, dokümantasyon, tampon |
| 8 | Pzt 07.12 | Teslim |

---

## EPİK 1: Analiz ve mimari tasarım (Faz 1 – Analiz) — Gün 1
1. [Görev] Gereksinim kataloğu ve kullanım senaryoları — FR/BR/EV/AC ID'leri, aktörler, kullanım senaryoları, izlenebilirlik tablosu. Çıktı: `docs/analiz/gereksinimler.md`.
2. [Görev] İş kuralları ve durum makineleri — Lead ve teklif durum makineleri, indirim/onay, mükerrer lead, satış/iptal, görev kuralları, rol/izin matrisi. Çıktı: `docs/analiz/is-kurallari.md`.
3. [Görev] ER diyagramı ve tablo şeması — CRM ve yardımcı servis veritabanları; constraint ve index'ler. Çıktı: `docs/mimari/er.md`.
4. [Görev] Mimari diyagram, modül sınırları ve ADR'ler — C4, hexagonal katmanlar, sekans diyagramları; eş zamanlılık, outbox, senkron yığın, DB yerleşimi, JWT RS256, gateway, loglama ADR'leri.
5. [Görev] REST ve event sözleşmeleri — `docs/api/rest.md`, `docs/api/events.md`.
6. [Görev] Mimari tasarımın onaya sunulması — `docs/mimari/onay-paketi.md` hazırlanır ve sunulur. Kabul: onay ve geri bildirimler kayıt altında.

## EPİK 2: Altyapı ve proje iskeleti (Faz 2 – Ana CRM) — Gün 2
7. [Görev] Monorepo, uv workspace ve multi-stage Dockerfile'lar — Lock dosyası; prod imajında geliştirme paketi yok; migration ayrı adım.
8. [Görev] Docker Compose — PostgreSQL 16 (servis başına ayrı DB ve kullanıcı), RabbitMQ 4.4, Redis 8, Mailpit; healthcheck'ler; `.env.example`. Kabul: `docker compose up` sonrası her şey healthy.
9. [Görev] Hexagonal modül iskeleti ve import-linter kontratları — Katman kuralları ve modüller arası bağımsızlık; domain/application framework bilmez.
10. [Görev] Ortak altyapı — pydantic-settings, JSON log, correlation ID middleware, problem+json hataları, `/health/live` ve `/health/ready`.
11. [Görev] CI pipeline (GitHub Actions) — ruff, lint-imports, unit ve integration testler (Postgres + RabbitMQ service container), frontend build (Node 24), docker build.
12. [Görev] Test altyapısı — Unit (DB'siz) ve integration (gerçek PostgreSQL ve RabbitMQ) ayrımı, fixture'lar.

## EPİK 3: Mesajlaşma altyapısı ve scheduler (Faz 2 – Ana CRM) — Gün 2
13. [Görev] Outbox tablosu ve EventPublisher portu — Event iş transaction'ında outbox'a yazılır; domain RabbitMQ bilmez.
14. [Görev] Outbox relay — `FOR UPDATE SKIP LOCKED`, persistent + mandatory + publisher confirms; ack sonrası `published_at`. Kabul: RabbitMQ kapalıyken event kaybolmaz, açılınca yayınlanır.
15. [Görev] RabbitMQ topolojisi — `crm.events` topic exchange, quorum kuyruklar, TTL'li retry, DLQ.
16. [Görev] Ortak consumer kütüphanesi ve mesaj şemaları — Idempotent işleme (`processed_messages`), 3 deneme, DLQ, correlation ID; paylaşımlı şemalar. Kabul: tekrar mesaj mükerrer iş üretmez; hatalı mesaj DLQ'ya düşer.
17. [Görev] Scheduler ve temizlik işleri — APScheduler 3.11 + `pg_try_advisory_xact_lock`; outbox ve processed_messages temizliği.
18. [Görev] Seed verisi — Admin, 2 ekip, yöneticiler, temsilciler; endüstriyel mutfak ekipmanı kataloğu; örnek lead'ler.
55. [Görev] pika 1.5 denemesi (spike) — `pika.Connection` ile publisher confirms, manual ack ve direct reply-to; sonuç ADR-0002'ye. Sorun çıkarsa pika 1.4 + BlockingConnection.

## EPİK 4: Kimlik, yetki ve denetim (Faz 2 – Ana CRM) — Gün 3
19. [Hikaye] Kullanıcı olarak JWT ile giriş yapmak istiyorum — RS256 access/refresh token. Kabul: yanlış bilgi 401, pasif kullanıcı giremez, deneme sınırı.
20. [Hikaye] Admin olarak kullanıcı, rol ve izin yönetmek istiyorum — Kabul: admin dışı 403; kullanıcı silinmez, pasife alınır; audit kaydı.
21. [Hikaye] Admin olarak ekip tanımlamak istiyorum — Ekip, yönetici, üyeler.
22. [Görev] RBAC ve kayıt seviyesinde yetki — `Actor` + `AccessScope`; repository'lerde merkezi filtre. Kabul: başkasının kaydı listede yok, detayda 404.
23. [Görev] Soft delete ve audit log altyapısı — Aynı transaction'da before/after diff.
24. [Hikaye] Yönetici olarak denetim kayıtlarını görüntülemek istiyorum — Filtreli, sayfalı; değiştirilemez.

## EPİK 5: Lead ve müşteri yönetimi (Faz 2 – Ana CRM) — Gün 3
25. [Hikaye] Satış temsilcisi olarak lead oluşturup listelemek istiyorum — Mükerrer kontrolü dahil. Kabul: e-posta/vergi no eşleşmesi 409; telefon eşleşmesi uyarı.
26. [Hikaye] Yönetici olarak lead atamak ve durumunu yönetmek istiyorum — Atama geçmişi, `LeadAssigned`, durum makinesi. Kabul: izinsiz geçiş 409.
27. [Hikaye] Satış temsilcisi olarak lead'i müşteriye dönüştürmek istiyorum — Tek transaction; ikinci dönüştürme engellenir.
28. [Hikaye] Satış temsilcisi olarak müşteri, iletişim, görüşme ve notları yönetmek istiyorum — Bireysel/kurumsal; görüşme geçmişi.

## EPİK 6: Ürün, teklif ve satış (Faz 2 – Ana CRM) — Gün 4
29. [Hikaye] Yönetici olarak kategori, ürün ve stok yönetmek istiyorum — Tür (fiziksel/hizmet), KDV oranı, aktif/pasif, stok hareketleri. Kabul: pasif ürün teklife eklenemez; stok negatif olamaz.
30. [Görev] Teklif domain modeli — Versiyon, fiyat/KDV snapshot'ı, indirim hesabı, durum makinesi; unit testler.
31. [Hikaye] Satış temsilcisi olarak çok kalemli teklif oluşturup revize etmek istiyorum — `QuoteCreated`, `QuoteRevised`. Kabul: onaylı versiyon değiştirilemez; fiyat değişimi eski teklifi etkilemez.
32. [Hikaye] Yönetici olarak eşiği aşan indirimleri onaylamak veya reddetmek istiyorum — `QuoteApprovalRequested`; eşik `system_settings`'te.
33. [Hikaye] Satış temsilcisi olarak onaylı tekliften satış oluşturmak istiyorum — `FOR UPDATE`, `sales.quote_id UNIQUE`, `SaleCompleted`. Kabul: süresi dolmuş/onaysız teklif 409; stok yetersizse satış yok.
34. [Hikaye] Satışı iptal etmek istiyorum — Tam iptal, stok iadesi, `SaleCancelled`, 30 gün kuralı.
35. [Görev] Eş zamanlı satış integration testleri — Aynı teklif iki kez; aynı stok için yarışan iki satış. Kabul: tek satış, stok negatif değil.
56. [Hikaye] Temsilci olarak teklifimin onaylandığını veya reddedildiğini bildirimle öğrenmek istiyorum — `QuoteDecided` (`quote.decided.approved|rejected`), ret gerekçesi bildirimde; otomatik onayda bildirim yok (ADR-0027).
57. [Görev] Taslak ve resmi teklif PDF'i — Taslakta "TASLAK – ONAYLANMAMIŞTIR" filigranı; resmi PDF yalnızca `quote.decided.approved` ile; `documents.variant` (ADR-0028). Kabul: onay bekleyen teklifin indirilen PDF'i filigranlı.

## EPİK 7: Görev ve aktivite yönetimi (Faz 2 – Ana CRM) — Gün 4
36. [Hikaye] Görev oluşturmak, atamak ve tamamlamak istiyorum — Tip, öncelik, son tarih; gecikmiş filtresi.
37. [Görev] LeadAssigned ile arama görevi oluşturan consumer — Kabul: aynı mesaj iki kez işlenince tek görev.
38. [Görev] Gecikme ve süre dolumu job'ları — `TaskOverdue` (görev başına bir kez) ve teklif süre dolumu.
39. [Hikaye] Temsilci değiştiğinde açık görevlerin aktarılmasını istiyorum — Tek transaction, audit, yeni `LeadAssigned`.
58. [Görev] Devirde görev zamanlarını yenile — Aktarılan açık görevlerde `overdue_notified_at = NULL`; `lead_assigned` görevin `due_at`'i yeni atanma anına göre (ADR-0022). Kabul: gecikmiş görev devralan yeni sahip 5 dk içinde bildirim alır.

## EPİK 8: Bildirim, PDF ve raporlama servisleri (Faz 3 – Entegrasyon) — Gün 5
40. [Hikaye] Kullanıcı olarak sistem içi ve e-posta bildirimi almak istiyorum — Notification Service; LeadAssigned, QuoteApprovalRequested, SaleCompleted, SaleCancelled, TaskOverdue, rapor sonuçları. Kabul: tekrar mesaj tek bildirim.
41. [Hikaye] Kullanıcı olarak bildirimleri anlık görmek istiyorum — WebSocket; token ilk mesajda; Origin kontrolü.
42. [Hikaye] Satış temsilcisi olarak teklif ve satış PDF'ini indirmek istiyorum — PDF Service (WeasyPrint); idempotent üretim; yetkili indirme. Kabul: PDF servisi kapalıyken teklif oluşturma çalışır.
43. [Hikaye] Yönetici olarak filtreli Excel raporları almak ve durumunu izlemek istiyorum — Reporting Service; satış ve teklif projeksiyonları; satış raporu ve temsilci performansı; `report_requests` durumu.
44. [Görev] Gateway ve Redis cache — nginx yönlendirmeleri (API, WebSocket, dosyalar, frontend); katalog ve izin cache'i, invalidation.
53. [Hikaye] Teklifin PDF önizlemesini anında görmek istiyorum (RabbitMQ RPC) — Senkron kuyruk iletişimi; direct reply-to, 5 sn timeout, servis kapalıyken hızlı 503, circuit breaker (ADR-0025, ADR-0026). Kabul: PDF servisi kapalıyken önizleme 503, teklif oluşturma 201.
54. [Hikaye] Admin olarak sistem durumunu görmek istiyorum (REST) — Servis sağlığı, kuyruk ve DLQ sayıları; 2 sn timeout; kapalı servis `down` (ADR-0025).

## EPİK 9: Frontend (Faz 4 – Tamamlama) — Gün 6
45. [Görev] Frontend iskeleti, giriş ve rol bazlı menü — Vue 3, Vite 8; token yenileme; 401/403 yönlendirmeleri.
46. [Hikaye] Lead, müşteri ve ürün ekranları
47. [Hikaye] Teklif, satış ve görev ekranları — Kalem editörü, onay, revizyon geçmişi, PDF; anlaşılır 409 mesajları.
48. [Hikaye] Bildirim, rapor ve yönetim ekranları — Bildirim zili, rapor talebi ve indirme, kullanıcı/ekip, audit log.

## EPİK 10: Gözlemlenebilirlik, test ve teslim (Faz 4 – Tamamlama) — Gün 6-8
49. [Görev] Graylog profili ve merkezi loglama — GELF; correlation ID ile servisler arası iz sürme.
50. [Görev] API Test Platformu ile CRM API testleri — `run-collection` CLI; giriş, uçtan uca akış ve negatif senaryolar; CI'da çalıştırma.
51. [Görev] Uçtan uca, kesinti ve yetki (IDOR) testleri — RabbitMQ kapalı, servis kapalı, tekrar mesaj, DLQ; başka temsilcinin kayıtları.
52. [Görev] Teslim dokümantasyonu ve demo — README, kurulum, diyagramların son hali, OpenAPI, event dokümanı, demo senaryosu, kabul kontrol listesi.
