import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app import apis
from backend.app.services.api_errors import AppError


def test_password_reset_endpoint_is_disabled_without_database_access(monkeypatch):
    monkeypatch.setattr(apis, '_get_active_session', lambda _: object())
    app = FastAPI()
    app.include_router(apis.router)
    # No account service or database state is available to this endpoint.
    with TestClient(app) as client, pytest.raises(AppError) as error:
        client.put('/api/database-accounts/password', json={'uid': 42, 'password': 'test-password'})
    assert (error.value.status_code, error.value.code) == (403, 'account.password_reset_disabled')
