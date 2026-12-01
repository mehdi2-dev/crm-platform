#!/bin/sh
# JWT RS256 anahtar çifti üretir (ADR-0004). Private key yalnızca crm-api'ye mount edilir;
# public key token doğrulayan tüm servislere verilir. secrets/ klasörü repoya girmez.
set -eu
dir="${1:-secrets}"
mkdir -p "$dir"
if [ -f "$dir/jwt_private.pem" ]; then
  echo "$dir/jwt_private.pem zaten var; üzerine yazılmadı." >&2
  exit 0
fi
openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 -out "$dir/jwt_private.pem"
openssl pkey -in "$dir/jwt_private.pem" -pubout -out "$dir/jwt_public.pem"
chmod 644 "$dir/jwt_private.pem" "$dir/jwt_public.pem"  # container'daki uid 10001 okuyabilsin
echo "Anahtarlar üretildi: $dir/jwt_private.pem, $dir/jwt_public.pem"
