"""identity uçları uçtan uca: gerçek PostgreSQL ve Redis (Redis yoksa fail-open)."""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from crm.config import Settings
from crm.entrypoints.api import create_app
from crm.entrypoints.cli import DEMO_DOMAIN, seed_demo
from crm.modules.identity.domain.model import DEFAULT_ROLE_PERMISSIONS

ROOT = Path(__file__).parents[3]
PASSWORD = "Demo-Parola-2026"
REDIS_URL = "redis://localhost:6379/15"


@pytest.fixture(scope="module")
def keys(tmp_path_factory):
    import subprocess

    folder = tmp_path_factory.mktemp("keys")
    subprocess.run(
        [str(ROOT / "deploy/scripts/gen-jwt-keys.sh"), str(folder)], check=True, capture_output=True
    )
    return folder


@pytest.fixture
def app(database_url, keys, engine):
    with engine.begin() as conn:  # her test seed'lenmiş temiz bir kimlik verisiyle başlar
        conn.execute(text("TRUNCATE audit_logs, refresh_tokens"))
        conn.execute(text("UPDATE teams SET manager_id = NULL, deleted_by = NULL"))
        conn.execute(
            text("UPDATE system_settings SET updated_by = NULL, value = '\"15.00\"'::jsonb")
        )
        conn.execute(text("DELETE FROM users; DELETE FROM teams; DELETE FROM role_permissions"))
        conn.execute(
            text("INSERT INTO role_permissions VALUES (:r, :p)"),
            [
                {"r": str(role), "p": perm}
                for role, perms in DEFAULT_ROLE_PERMISSIONS.items()
                for perm in perms
            ],
        )
    settings = Settings(
        database_url=database_url,
        redis_url=REDIS_URL,
        jwt_private_key_file=str(keys / "jwt_private.pem"),
        jwt_public_keys=f"k1={keys / 'jwt_public.pem'}",
        cookie_secure=False,
        bcrypt_rounds=4,
    )
    application = create_app(settings)
    container = application.state.container
    container.redis.flushdb()
    seed_demo(container, PASSWORD)
    return application


@pytest.fixture
def client(app):
    return TestClient(app)


def login(client, who: str, password: str = PASSWORD):
    return client.post(
        "/api/v1/auth/login", json={"email": f"{who}@{DEMO_DOMAIN}", "password": password}
    )


def bearer(client, who: str) -> dict[str, str]:
    response = login(client, who)
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_login_returns_token_cookie_and_permissions(client):
    response = login(client, "ayse.yilmaz")
    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "Bearer" and body["expires_in"] == 900
    assert body["user"]["role"] == "sales_rep"
    assert "quotes.approve" not in body["user"]["permissions"]
    cookie = response.headers["set-cookie"]
    assert "crm_refresh=" in cookie and "HttpOnly" in cookie and "Path=/api/v1/auth" in cookie
    assert "samesite=strict" in cookie.lower()
    assert "refresh" not in body  # refresh token gövdede dönmez


def test_wrong_password_and_unknown_user_look_the_same(client):
    a = login(client, "ayse.yilmaz", "Yanlis-Parola-1")
    b = login(client, "yok.kimse", "Yanlis-Parola-1")
    assert a.status_code == b.status_code == 401
    assert a.json()["code"] == b.json()["code"] == "invalid_credentials"


def test_rate_limit_after_five_failures(client):
    for _ in range(5):
        assert login(client, "mert.kaya", "Yanlis-Parola-1").status_code == 401
    response = login(client, "mert.kaya")  # doğru parola da engellenir
    assert response.status_code == 429
    assert int(response.headers["Retry-After"]) > 0


def test_refresh_rotates_and_reuse_revokes_family(client):
    login(client, "ayse.yilmaz")
    old_cookie = client.cookies.get("crm_refresh")
    first = client.post("/api/v1/auth/refresh")
    assert first.status_code == 200
    new_cookie = client.cookies.get("crm_refresh")
    assert new_cookie != old_cookie

    # Çalınmış eski token tekrar kullanılırsa tüm aile iptal edilir.
    client.cookies.set("crm_refresh", old_cookie, path="/api/v1/auth")
    assert client.post("/api/v1/auth/refresh").json()["code"] == "invalid_refresh_token"
    client.cookies.set("crm_refresh", new_cookie, path="/api/v1/auth")
    assert client.post("/api/v1/auth/refresh").status_code == 401


def test_logout_revokes_refresh_token(client):
    headers = bearer(client, "ayse.yilmaz")
    cookie = client.cookies.get("crm_refresh")
    assert client.post("/api/v1/auth/logout", headers=headers).status_code == 204
    client.cookies.set("crm_refresh", cookie, path="/api/v1/auth")
    assert client.post("/api/v1/auth/refresh").status_code == 401


@pytest.mark.parametrize(
    "headers,code",
    [
        ({}, "authentication_required"),
        ({"Authorization": "Bearer abc.def.ghi"}, "invalid_token"),
        ({"Authorization": "Basic xyz"}, "authentication_required"),
    ],
)
def test_bad_tokens(client, headers, code):
    response = client.get("/api/v1/auth/me", headers=headers)
    assert response.status_code == 401
    assert response.json()["code"] == code
    assert response.headers["WWW-Authenticate"] == "Bearer"


def test_permission_then_scope_policy(client):
    """rest.md §1.6: izin yoksa 403; kapsam dışı kayıt 404."""
    rep = bearer(client, "ayse.yilmaz")
    assert client.get("/api/v1/users", headers=rep).status_code == 403

    manager = bearer(client, "can.demir")
    own = client.get("/api/v1/users", headers=manager).json()
    names = {u["full_name"] for u in own["items"]}
    assert names == {"Can Demir", "Ayşe Yılmaz", "Mert Kaya"}

    admin = bearer(client, "admin")
    everyone = client.get("/api/v1/users?page_size=100", headers=admin).json()
    other_team_user = next(u for u in everyone["items"] if u["full_name"] == "Burak Öztürk")
    response = client.get(f"/api/v1/users/{other_team_user['id']}", headers=manager)
    assert response.status_code == 404 and response.json()["code"] == "resource_not_found"
    assert client.get(f"/api/v1/users/{uuid.uuid4()}", headers=manager).status_code == 404


def test_deactivated_user_is_locked_out_immediately(client):
    admin = bearer(client, "admin")
    rep = bearer(client, "mert.kaya")
    users = client.get("/api/v1/users?q=Mert", headers=admin).json()["items"]
    response = client.post(f"/api/v1/users/{users[0]['id']}/deactivate", headers=admin)
    assert response.status_code == 200 and response.json()["is_active"] is False
    assert client.get("/api/v1/auth/me", headers=rep).status_code == 401  # cache invalidate edildi
    assert login(client, "mert.kaya").status_code == 401


def test_team_manager_and_admin_lockout_rules(client):
    admin = bearer(client, "admin")
    users = {
        u["full_name"]: u
        for u in client.get("/api/v1/users?page_size=100", headers=admin).json()["items"]
    }
    response = client.post(f"/api/v1/users/{users['Can Demir']['id']}/deactivate", headers=admin)
    assert response.json()["code"] == "team_manager_conflict"
    response = client.post(
        f"/api/v1/users/{users['Sistem Yöneticisi']['id']}/deactivate", headers=admin
    )
    assert response.json()["code"] == "admin_lockout"
    response = client.put(
        "/api/v1/roles/admin/permissions", headers=admin, json={"permissions": ["users.manage"]}
    )
    assert response.status_code == 409 and response.json()["code"] == "admin_lockout"


def test_create_user_validations_and_audit(client, engine):
    admin = bearer(client, "admin")
    body = {
        "email": "yeni@demo.crm.local",
        "full_name": "Yeni Kişi",
        "password": "Mutfak-2026x",
        "role": "sales_rep",
    }
    created = client.post("/api/v1/users", headers=admin, json=body)
    assert created.status_code == 201 and created.headers["Location"].endswith(created.json()["id"])
    assert client.post("/api/v1/users", headers=admin, json=body).json()["code"] == "email_taken"
    weak = {**body, "email": "zayif@demo.crm.local", "password": "kisa"}
    assert client.post("/api/v1/users", headers=admin, json=weak).json()["code"] == "weak_password"
    with engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT actor_type, after FROM audit_logs "
                "WHERE action = 'user.created' AND entity_id = :id"
            ),
            {"id": created.json()["id"]},
        ).one()
    assert row.actor_type == "user"
    assert "password_hash" not in row.after and row.after["email"] == "yeni@demo.crm.local"


def test_role_permission_change_applies_without_relogin(client):
    admin = bearer(client, "admin")
    manager = bearer(client, "can.demir")
    assert client.get("/api/v1/audit-logs", headers=manager).status_code == 200
    perms = client.get("/api/v1/roles", headers=admin).json()
    manager_perms = next(r["permissions"] for r in perms if r["code"] == "manager")
    reduced = [p for p in manager_perms if p != "audit.read"]
    assert (
        client.put(
            "/api/v1/roles/manager/permissions", headers=admin, json={"permissions": reduced}
        ).status_code
        == 200
    )
    assert client.get("/api/v1/audit-logs", headers=manager).status_code == 403


def test_manager_sees_only_team_audit_logs(client):
    admin = bearer(client, "admin")
    manager = bearer(client, "can.demir")
    all_logs = client.get("/api/v1/audit-logs?page_size=100", headers=admin).json()
    team_logs = client.get("/api/v1/audit-logs?page_size=100", headers=manager).json()
    assert 0 < team_logs["total"] < all_logs["total"]
    me = client.get("/api/v1/auth/me", headers=manager).json()
    assert {log["team_id"] for log in team_logs["items"]} == {me["team_id"]}


def test_settings_validation(client):
    admin = bearer(client, "admin")
    ok = client.put(
        "/api/v1/settings/discount_approval_threshold", headers=admin, json={"value": "20"}
    )
    assert ok.json() == {"key": "discount_approval_threshold", "value": "20.00"}
    bad = client.put(
        "/api/v1/settings/discount_approval_threshold", headers=admin, json={"value": "150"}
    )
    assert bad.status_code == 422 and bad.json()["code"] == "invalid_setting_value"
    assert client.put("/api/v1/settings/nope", headers=admin, json={"value": 1}).status_code == 404


def test_team_delete_requires_no_members(client):
    admin = bearer(client, "admin")
    teams = client.get("/api/v1/teams", headers=admin).json()["items"]
    response = client.delete(f"/api/v1/teams/{teams[0]['id']}", headers=admin)
    assert response.status_code == 409 and response.json()["code"] == "resource_in_use"
    empty = client.post("/api/v1/teams", headers=admin, json={"name": "Geçici Ekip"}).json()
    assert (
        client.post("/api/v1/teams", headers=admin, json={"name": "geçici  ekip"}).json()["code"]
        == "team_name_taken"
    )
    assert client.delete(f"/api/v1/teams/{empty['id']}", headers=admin).status_code == 204
    assert client.get(f"/api/v1/teams/{empty['id']}", headers=admin).status_code == 404


def test_change_password_ends_other_sessions(client):
    headers = bearer(client, "zeynep.arslan")
    body = {"current_password": PASSWORD, "new_password": "Yeni-Parola-2026"}
    assert client.put("/api/v1/auth/me/password", headers=headers, json=body).status_code == 204
    assert client.post("/api/v1/auth/refresh").status_code == 401
    assert login(client, "zeynep.arslan").status_code == 401
    assert login(client, "zeynep.arslan", "Yeni-Parola-2026").status_code == 200
