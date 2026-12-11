"""Testes da FASE 1: config, DB, health, auth, settings, logging."""


def test_health_ok(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["db"]["ok"] is True
    assert body["real_trading_armed"] is False  # sempre desarmado no boot
    names = {i["name"] for i in body["integrations"]}
    assert {"dexscreener", "pumpfun", "bitquery", "jupiter"} <= names


def test_integrations_report_not_configured(client):
    body = client.get("/api/health").json()
    states = {i["name"]: i["state"] for i in body["integrations"]}
    assert states["pumpfun"] == "not_configured"
    assert states["bitquery"] == "not_configured"


def test_write_requires_token(client):
    r = client.put("/api/settings/position_size_usd", json={"value": 3.0})
    assert r.status_code == 401


def test_setting_update_with_token_and_audit(client):
    headers = {"X-API-Token": "test-token"}
    r = client.put("/api/settings/position_size_usd", json={"value": 3.0}, headers=headers)
    assert r.status_code == 200
    settings = client.get("/api/settings").json()["settings"]
    assert settings["position_size_usd"]["value"] == 3.0
    audit = client.get("/api/audit-log").json()["items"]
    assert any(a["action"] == "setting.update" and a["subject"] == "position_size_usd" for a in audit)


def test_arm_real_blocked_without_env(client):
    headers = {"X-API-Token": "test-token"}
    r = client.post("/api/execution/arm",
                    json={"confirm_phrase": "ARMAR EXECUCAO REAL"}, headers=headers)
    assert r.status_code == 403  # ENABLE_REAL_TRADING=false


def test_secret_masking():
    from app.core.logging import mask_secrets

    keypair = "[" + ",".join(str(i % 256) for i in range(64)) + "]"
    assert "KEYPAIR_REDACTED" in mask_secrets(f"key={keypair}")
    assert "[REDACTED]" in mask_secrets("Authorization: Bearer pf_live_abc123XYZ")
    assert "pf_live_abc123XYZ" not in mask_secrets("token=pf_live_abc123XYZ")


def test_overview_no_fake_data(client):
    from app.database import session_scope
    from app.models.execution import Position
    body = client.get("/api/overview").json()
    assert body["open_positions"] == 0
    # win_rate: None sem posicoes fechadas; numero real quando ha historico
    with session_scope() as s:
        n_closed = s.query(Position).filter_by(state="closed").count()
    if n_closed == 0:
        assert body["win_rate"] is None  # None, nunca zero inventado
    else:
        assert 0.0 <= body["win_rate"] <= 1.0
    assert body["capital_authorized_usd"] == 20.0
