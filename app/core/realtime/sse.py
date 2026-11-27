"""Stream SSE (text/event-stream) de una conexión.

Formato: https://html.spec.whatwg.org/multipage/server-sent-events.html

Lo que recibe el navegador:
- `retry: 3000` al conectar (cuánto esperar antes de reconectarse).
- `event: ready` al conectar: el navegador recarga su vista (pudo perderse
  algo mientras estaba desconectado).
- Un evento por cada cambio que su rol puede recibir (`event: orders.changed`,
  `data: {...}`).
- `: ping` (comentario) cada `heartbeat` segundos sin eventos, para que los
  proxies no corten la conexión por inactividad y para detectar si el
  navegador se fue.
- `event: reconnect` antes de cerrar porque el access token venció: el
  navegador renueva el token y se vuelve a conectar de inmediato. Si el
  usuario se desactivó, el stream se cierra sin más y la reconexión responde
  401.

Sin dependencias de la BD ni de FastAPI: se prueba solo con asyncio.
"""

import asyncio
import logging
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import UTC, datetime

from app.core.realtime.audience import Subscriber
from app.core.realtime.broker import EventBroker

logger = logging.getLogger(__name__)

RETRY_MS = 3000
ACTIVE_CHECK_SECONDS = 300  # cada cuánto se revisa que el usuario siga activo


def format_event(event: str, data: str) -> str:
    # `data` es JSON de una sola línea (json.dumps no deja saltos de línea)
    return f"event: {event}\ndata: {data}\n\n"


def format_comment(text: str) -> str:
    return f": {text}\n\n"


async def event_stream(
    broker: EventBroker,
    subscriber: Subscriber,
    *,
    expires_at: datetime,
    heartbeat: float,
    is_disconnected: Callable[[], Awaitable[bool]] | None = None,
    still_active: Callable[[], bool] | None = None,
    active_check_seconds: float = ACTIVE_CHECK_SECONDS,
) -> AsyncIterator[str]:
    """Eventos de una conexión hasta que el navegador se va o vence el token.

    `still_active` es síncrona (consulta la BD con una sesión corta) y se
    ejecuta en un hilo aparte para no bloquear el event loop.
    """
    subscription = broker.subscribe(subscriber)
    try:
        yield f"retry: {RETRY_MS}\n\n"
        yield format_event("ready", "{}")
        last_check = time.monotonic()

        while True:
            remaining = (expires_at - datetime.now(UTC)).total_seconds()
            if remaining <= 0:
                yield format_event("reconnect", '{"reason":"token_expired"}')
                return

            try:
                event = await asyncio.wait_for(
                    subscription.get(), timeout=min(heartbeat, remaining)
                )
            except TimeoutError:
                if is_disconnected is not None and await is_disconnected():
                    return
                if (
                    still_active is not None
                    and time.monotonic() - last_check >= active_check_seconds
                ):
                    last_check = time.monotonic()
                    if not await _safe_check(still_active):
                        return
                yield format_comment("ping")
                continue

            yield format_event(event.type, event.to_client_json())
    finally:
        broker.unsubscribe(subscription)


async def _safe_check(still_active: Callable[[], bool]) -> bool:
    try:
        return await asyncio.to_thread(still_active)
    except Exception:
        # Si la BD no responde no se corta el stream: se revisa en la siguiente
        logger.warning("No se pudo verificar el usuario del stream", exc_info=True)
        return True
