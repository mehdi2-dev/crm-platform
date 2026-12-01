#!/bin/sh
# Servis başına veritabanı ve iki kullanıcı (er.md §4, ADR-0003):
#   <servis>_migrator: şema sahibi, yalnızca migration adımı kullanır
#   <servis>_app:      uygulama kullanıcısı; SELECT/INSERT/UPDATE, yalnızca kendi veritabanı
# Parolalar ortam değişkenlerinden gelir (.env.example).
set -eu

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres \
     -c 'REVOKE CONNECT ON DATABASE postgres FROM PUBLIC;'

for svc in crm notification pdf reporting; do
  upper=$(echo "$svc" | tr '[:lower:]' '[:upper:]')
  eval migrator_pw="\${${upper}_MIGRATOR_PASSWORD}"
  eval app_pw="\${${upper}_APP_PASSWORD}"
  psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres \
       -v svc="$svc" -v migrator="${svc}_migrator" -v app="${svc}_app" -v migrator_pw="$migrator_pw" -v app_pw="$app_pw" <<'SQL'
CREATE ROLE :"migrator" LOGIN PASSWORD :'migrator_pw';
CREATE ROLE :"app" LOGIN PASSWORD :'app_pw';
CREATE DATABASE :"svc" OWNER :"migrator";
REVOKE CONNECT ON DATABASE :"svc" FROM PUBLIC;
GRANT CONNECT ON DATABASE :"svc" TO :"migrator", :"app";
SQL
  psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$svc" -v migrator="${svc}_migrator" -v app="${svc}_app" <<'SQL'
ALTER SCHEMA public OWNER TO :"migrator";
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO :"app";
ALTER DEFAULT PRIVILEGES FOR ROLE :"migrator" IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE ON TABLES TO :"app";
ALTER DEFAULT PRIVILEGES FOR ROLE :"migrator" IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO :"app";
SQL
done
