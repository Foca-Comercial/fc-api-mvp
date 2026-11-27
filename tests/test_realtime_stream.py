"""Endpoint GET /events/stream: autenticación propia (sin retener la sesión) y
formato del stream. El reparto de eventos se prueba en test_realtime_core."""

import time
from contextlib import nullcontext

import jwt
import pytest

from app.api.routers.realtime.realtime_router import get_session_factory
from app.core.config import settings
from app.main import app
from tests.helpers import API

STREAM = f"{API}/events/stream"


def _token(id_user: int, *, seconds: int, roles=("GESTOR_COMERCIAL",)) -> str:
    payload = {
        "sub": str(id_user),
        "exp": int(time.time()) + seconds,
        "roles": list(roles),
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


@pytest.fixture()
def stream_client(client, db):
    """El TestClient con la fábrica de sesiones del stream apuntando a la sesión
    de pruebas (el stream no usa get_db)."""
    app.dependency_overrides[get_session_factory] = lambda: lambda: nullcontext(db)
    return client


def test_sin_token_responde_401(stream_client):
    assert stream_client.get(STREAM).status_code == 401


def test_token_invalido_responde_401(stream_client):
    response = stream_client.get(
        STREAM, headers={"Authorization": "Bearer no-es-un-jwt"}
    )
    assert response.status_code == 401


def test_token_vencido_responde_401(stream_client, data):
    token = _token(data.taker.id_user, seconds=-10)
    response = stream_client.get(STREAM, headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401


def test_usuario_inactivo_responde_401(stream_client, data, db):
    data.taker.active = False
    db.commit()
    token = _token(data.taker.id_user, seconds=60)
    response = stream_client.get(STREAM, headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401


def test_stream_valido_envia_ready_y_cierra_al_vencer_el_token(stream_client, data):
    # Token que vence en 2 s: el stream se cierra solo y el TestClient lo lee entero
    token = _token(data.taker.id_user, seconds=2)
    response = stream_client.get(STREAM, headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.headers["cache-control"] == "no-cache, no-transform"
    body = response.text
    assert body.startswith("retry: ")
    assert "event: ready\ndata: {}\n\n" in body
    assert body.endswith('event: reconnect\ndata: {"reason":"token_expired"}\n\n')
