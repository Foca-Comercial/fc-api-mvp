"""Oyente de PostgreSQL (LISTEN) para el tiempo real.

Uno por proceso, en un hilo propio, con una conexión dedicada (fuera del pool
de SQLAlchemy, para no ocupar una de las conexiones de las peticiones). Cada
NOTIFY que llega se entrega al broker, que lo reparte a las conexiones SSE.

Si la conexión se cae (reinicio de la BD, red), se reintenta con espera
creciente y, al volver, se manda RESYNC a todos: los avisos de mientras estuvo
caída se perdieron, así que los navegadores recargan.

Se arranca y se detiene en el lifespan de la app (main.py), solo si
REALTIME_ENABLED.
"""

import logging
import select
import threading

import psycopg2
import psycopg2.extensions
from sqlalchemy.engine import make_url

from app.core.realtime.broker import EventBroker
from app.core.realtime.events import RealtimeEvent
from app.core.realtime.publisher import CHANNEL

logger = logging.getLogger(__name__)

POLL_SECONDS = 5.0
BACKOFF_SECONDS = (1, 2, 5, 10, 30)


def libpq_dsn(database_url: str) -> str:
    """URL de SQLAlchemy (postgresql+psycopg2://...) a una que entienda libpq
    (postgresql://...), conservando usuario, clave, host y parámetros (sslmode)."""
    return (
        make_url(database_url)
        .set(drivername="postgresql")
        .render_as_string(hide_password=False)
    )


class PgEventListener:
    def __init__(self, database_url: str, broker: EventBroker) -> None:
        self._dsn = libpq_dsn(database_url)
        self._broker = broker
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._connection: psycopg2.extensions.connection | None = None

    def start(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(
            target=self._run, name="realtime-listener", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=POLL_SECONDS + 1)
            self._thread = None

    # ----- Hilo -----
    def _run(self) -> None:
        attempt = 0
        connected_before = False
        while not self._stop.is_set():
            try:
                self._connect()
                if connected_before:
                    self._broker.broadcast_resync()
                connected_before = True
                attempt = 0
                logger.info("Tiempo real: escuchando el canal %s", CHANNEL)
                self._listen()
            except Exception:
                if self._stop.is_set():
                    break
                wait = BACKOFF_SECONDS[min(attempt, len(BACKOFF_SECONDS) - 1)]
                attempt += 1
                logger.warning(
                    "Tiempo real: se perdió la conexión con la BD; reintento en %ss",
                    wait,
                    exc_info=True,
                )
                self._stop.wait(wait)
            finally:
                self._close()

    def _connect(self) -> None:
        connection = psycopg2.connect(
            self._dsn,
            # Detecta una conexión muerta aunque no haya tráfico
            keepalives=1,
            keepalives_idle=30,
            keepalives_interval=10,
            keepalives_count=3,
            application_name="fc-api-realtime",
        )
        connection.set_isolation_level(psycopg2.extensions.ISOLATION_LEVEL_AUTOCOMMIT)
        with connection.cursor() as cursor:
            cursor.execute(f"LISTEN {CHANNEL};")
        self._connection = connection

    def _listen(self) -> None:
        connection = self._connection
        assert connection is not None
        while not self._stop.is_set():
            ready, _, _ = select.select([connection], [], [], POLL_SECONDS)
            if not ready:
                continue
            connection.poll()
            while connection.notifies:
                notify = connection.notifies.pop(0)
                self._deliver(notify.payload)

    def _deliver(self, payload: str) -> None:
        try:
            event = RealtimeEvent.from_payload(payload)
        except ValueError:
            logger.warning("Tiempo real: aviso con formato inválido descartado")
            return
        self._broker.dispatch(event)

    def _close(self) -> None:
        if self._connection is not None:
            try:
                self._connection.close()
            except Exception:
                logger.debug("Tiempo real: error al cerrar la conexión", exc_info=True)
            self._connection = None
