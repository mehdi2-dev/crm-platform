#!/usr/bin/env bash
# CRM API koleksiyonlarını api-test-platform'un run-collection komutuyla çalıştırır (CRM-60).
#
#   tests/api-collections/run.sh                 # tüm koleksiyonlar
#   tests/api-collections/run.sh 02-lead-teklif-satis.json
#
# Ortam değişkenleri:
#   ATP_DIR        api-test-platform/backend klasörü (varsayılan: ../api-test-platform/backend)
#   ATP_PYTHON     o klasörün bağımlılıkları kurulu Python'u (varsayılan: $ATP_DIR/.venv/bin/python
#                  varsa o, yoksa python3)
#   BASE_URL       CRM API kökü (varsayılan: http://localhost:8080/api/v1, gateway)
#   SEED_PASSWORD  demo kullanıcı parolası; yoksa .env'den okunur
#   REPORT_DIR     JUnit raporları (varsayılan: tests/api-collections/reports)
#
# Bir koleksiyon kalsa bile hepsi çalışır; en az biri kalırsa çıkış kodu 1 olur.
set -uo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
ATP_DIR="$(cd "${ATP_DIR:-$ROOT/../api-test-platform/backend}" && pwd)" || {
  echo "api-test-platform bulunamadı; ATP_DIR verin" >&2
  exit 2
}
if [[ -z "${ATP_PYTHON:-}" ]]; then
  if [[ -x "$ATP_DIR/.venv/bin/python" ]]; then ATP_PYTHON="$ATP_DIR/.venv/bin/python"; else ATP_PYTHON=python3; fi
fi
BASE_URL="${BASE_URL:-http://localhost:8080/api/v1}"
REPORT_DIR="${REPORT_DIR:-$HERE/reports}"
if [[ -z "${SEED_PASSWORD:-}" && -f "$ROOT/.env" ]]; then
  SEED_PASSWORD="$(grep -E '^SEED_PASSWORD=' "$ROOT/.env" | cut -d= -f2-)"
fi
if [[ -z "${SEED_PASSWORD:-}" ]]; then
  echo "SEED_PASSWORD yok (ortam değişkeni veya .env)" >&2
  exit 2
fi
# Parola komut satırında görünmesin: --secret password değeri ortamdan okur.
export password="$SEED_PASSWORD"

if [[ $# -gt 0 ]]; then
  files=()
  for name in "$@"; do files+=("$HERE/$(basename "$name")"); done
else
  files=("$HERE"/*.json)
fi

mkdir -p "$REPORT_DIR"
failed=0
for file in "${files[@]}"; do
  name="$(basename "$file" .json)"
  # Uygulamanın .env'i CRM'inkine karışmasın diye kendi klasöründe çalışır.
  (
    cd "$ATP_DIR" && "$ATP_PYTHON" -m app.cli run-collection "$file" \
      --var "base_url=$BASE_URL" \
      --var rep_email=ayse.yilmaz@demo.crm.local \
      --var manager_email=can.demir@demo.crm.local \
      --var other_rep_email=burak.ozturk@demo.crm.local \
      --secret password \
      --junit "$REPORT_DIR/$name.xml"
  ) || failed=1
  echo
done
exit "$failed"
