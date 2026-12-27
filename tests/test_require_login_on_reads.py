import sys
import types

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config.handlers import get_exception_handlers
from app.routers.router_wrapper import RouterWrapper

_real_bindings = sys.modules.get("app.config.bindings")
_fake_bindings = types.ModuleType("app.config.bindings")
_fake_bindings.inject = lambda f: f
sys.modules["app.config.bindings"] = _fake_bindings
try:
    import app.routers.impl.notification_router as notification_router
    from app.routers.impl.firebase_config_router import FirebaseConfigRouter
    from app.routers.impl.ntfy_config_router import NtfyConfigRouter
finally:
    if _real_bindings is None:
        del sys.modules["app.config.bindings"]
    else:
        sys.modules["app.config.bindings"] = _real_bindings


class User:
    permissions = []


class StubAuth:
    async def get_authenticated_user(self, token):
        return User() if token == "Bearer good" else None


class StubNotifications:
    def get_all_paginated(self, offset=0):
        return []

    def get_ntfy_credentials(self):
        return {"user": "u", "password": "p", "topic": "t"}


class StubFirebase:
    def is_configured(self):
        return False


def build(cls, prefix, **attrs):
    r = object.__new__(cls)
    r.auth_client = StubAuth()
    for k, v in attrs.items():
        setattr(r, k, v)
    RouterWrapper.__init__(r, prefix=prefix)
    return r.get_fastapi_router()


@pytest.fixture()
def client(tmp_path, monkeypatch):
    (tmp_path / "a.jpg").write_bytes(b"jpg")
    monkeypatch.setattr(notification_router, "SNAPSHOTS_DIR", str(tmp_path))
    app = FastAPI()
    for exc, handler in get_exception_handlers():
        app.add_exception_handler(exc, handler)
    svc = StubNotifications()
    app.include_router(build(notification_router.NotificationRouter, "/notification", notification_service=svc))
    app.include_router(build(NtfyConfigRouter, "/ntfy-config", notification_service=svc))
    app.include_router(build(FirebaseConfigRouter, "/firebase-config", firebase_service=StubFirebase()))
    return TestClient(app)


GOOD = {"Authorization": "Bearer good"}


@pytest.mark.parametrize("path", ["/notification/", "/notification", "/notification/snapshot/a.jpg"])
def test_protected_without_token_is_403(client, path):
    assert client.get(path).status_code == 403
    assert client.get(path, headers={"Authorization": "Bearer bad"}).status_code == 403


@pytest.mark.parametrize("path", ["/notification/", "/notification", "/notification/snapshot/a.jpg"])
def test_protected_with_token_is_200(client, path):
    assert client.get(path, headers=GOOD).status_code == 200


def test_list_does_not_accept_query_token(client):
    assert client.get("/notification/?auth_token=good").status_code == 403


def test_snapshot_accepts_query_token(client):
    assert client.get("/notification/snapshot/a.jpg?auth_token=good").status_code == 200
    assert client.get("/notification/snapshot/a.jpg?auth_token=bad").status_code == 403


def test_missing_snapshot_with_token_is_404(client):
    assert client.get("/notification/snapshot/zz.jpg", headers=GOOD).status_code == 404


def test_ntfy_credentials_stay_open(client):
    r = client.get("/ntfy-config/credentials")
    assert r.status_code == 200
    assert r.json()["topic"] == "t"


def test_firebase_status_stays_open(client):
    r = client.get("/firebase-config/status")
    assert r.status_code == 200
    assert r.json() == {"configured": False}
