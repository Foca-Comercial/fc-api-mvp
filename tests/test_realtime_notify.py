"""Tiempo real contra PostgreSQL: NOTIFY transaccional y oyente LISTEN.

Estos tests SÍ confirman transacciones (es la única forma de que PostgreSQL
entregue un NOTIFY), pero solo ejecutan pg_notify: no escriben datos.
"""

import os
import select
import time

import psycopg2
import psycopg2.extensions
from sqlalchemy.orm import Session

from app.core.realtime import publisher
from app.core.realtime.events import RealtimeEvent
from app.core.realtime.listener import PgEventListener, libpq_dsn
from app.db.database import engine

TEST_DATABASE_URL = os.environ["TEST_DATABASE_URL"]  # la valida conftest.py

EVENT = RealtimeEvent(type="orders.changed", data={"action": "created", "ids": [1]})


def _listening_connection():
    connection = psycopg2.connect(libpq_dsn(TEST_DATABASE_URL))
    connection.set_isolation_level(psycopg2.extensions.ISOLATION_LEVEL_AUTOCOMMIT)
    with connection.cursor() as cursor:
        cursor.execute(f"LISTEN {publisher.CHANNEL};")
    return connection


def _received(connection, timeout: float = 2.0) -> list[str]:
    payloads = []
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if select.select([connection], [], [], 0.1)[0]:
            connection.poll()
            while connection.notifies:
                payloads.append(connection.notifies.pop(0).payload)
            if payloads:
                break
    return payloads


def test_libpq_dsn_quita_el_driver_de_sqlalchemy():
    dsn = libpq_dsn("postgresql+psycopg2://u:clave@host:5433/bd?sslmode=require")
    assert dsn == "postgresql://u:clave@host:5433/bd?sslmode=require"


def test_notify_llega_solo_al_confirmar():
    listener = _listening_connection()
    try:
        with Session(engine) as db:
            publisher.publish(db, EVENT)
            # Aún sin commit: PostgreSQL no lo entrega
            assert _received(listener, timeout=0.3) == []
            db.commit()
        payloads = _received(listener)
        assert [RealtimeEvent.from_payload(p) for p in payloads] == [EVENT]
    finally:
        listener.close()


def test_notify_no_llega_si_la_transaccion_se_revierte():
    listener = _listening_connection()
    try:
        with Session(engine) as db:
            publisher.publish(db, EVENT)
            db.rollback()
        assert _received(listener, timeout=0.5) == []
    finally:
        listener.close()


def test_evento_demasiado_grande_se_envia_sin_ids():
    listener = _listening_connection()
    big = RealtimeEvent(
        type="orders.changed",
        data={"action": "created", "ids": list(range(5000)), "dates": ["2026-11-26"]},
    )
    try:
        with Session(engine) as db:
            publisher.publish(db, big)
            db.commit()
        (payload,) = _received(listener)
        assert RealtimeEvent.from_payload(payload).data == {
            "action": "created",
            "dates": ["2026-11-26"],
        }
    finally:
        listener.close()


class _RecordingBroker:
    def __init__(self) -> None:
        self.events: list[RealtimeEvent] = []

    def dispatch(self, event: RealtimeEvent) -> None:
        self.events.append(event)

    def broadcast_resync(self) -> None:  # pragma: no cover - solo al reconectar
        pass


def test_el_oyente_entrega_los_avisos_al_broker():
    broker = _RecordingBroker()
    listener = PgEventListener(TEST_DATABASE_URL, broker)  # type: ignore[arg-type]
    listener.start()
    try:
        # Espera a que haya ejecutado LISTEN (antes, el aviso se perdería)
        deadline = time.monotonic() + 5
        while listener._connection is None and time.monotonic() < deadline:
            time.sleep(0.05)
        assert listener._connection is not None, "el oyente no se conectó"

        with Session(engine) as db:
            publisher.publish(db, EVENT)
            db.commit()

        deadline = time.monotonic() + 5
        while not broker.events and time.monotonic() < deadline:
            time.sleep(0.05)
        assert broker.events == [EVENT]
    finally:
        listener.stop()
