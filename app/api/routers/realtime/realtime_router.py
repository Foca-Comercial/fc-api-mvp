"""Stream de eventos en tiempo real (SSE): GET /api/v1/events/stream.

Una conexión por pestaña. El navegador manda el mismo `Authorization: Bearer`
de siempre (lo lee con fetch, no con EventSource, que no permite headers) y el
servidor le envía solo los eventos que su rol puede recibir
(app/core/realtime/audience.py). Formato del stream: app/core/realtime/sse.py.

**Excepción consciente a SecuredRouter:** sus dependencias de rol pasan por
`get_current_user` → `get_db`, y una dependencia con `yield` vive lo que dure
la respuesta; en un stream de hasta 60 minutos eso dejaría una conexión del
pool ocupada por cada pestaña abierta. Aquí la autenticación aplica las mismas
reglas (token válido, usuario existente y activo, roles del JWT) con una
sesión corta que se cierra antes de empezar a transmitir. Quién recibe qué lo
decide audience.py (seguro por defecto: sin regla, solo ADMINISTRADOR).

En producción el front se conecta directo a la URL de la API (no por el
rewrite del static site, que agrupa la respuesta en bloques): requiere
CORS_ORIGINS con el dominio del front.
"""

from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.api.dependencies import oauth2_scheme
from app.core.config import settings
from app.core.realtime.audience import Subscriber
from app.core.realtime.broker import broker
from app.core.realtime.sse import event_stream
from app.core.security import decode_access_token
from app.db.database import SessionLocal
from app.repositories.securityModule.user_repository import user_repository
from app.utils.exceptions.business_exceptions import UnauthorizedError

router = APIRouter(prefix="/events", tags=["Realtime"])

SessionFactory = Callable[[], AbstractContextManager[Session]]


def get_session_factory() -> SessionFactory:
    """Fábrica de sesiones cortas (`with factory() as db:`). Los tests la
    reemplazan por la sesión de pruebas."""
    return SessionLocal


@dataclass(frozen=True)
class StreamUser:
    subscriber: Subscriber
    expires_at: datetime


def _user_is_active(factory: SessionFactory, id_user: int) -> bool:
    with factory() as db:
        user = user_repository.get(db, id_user)
        return user is not None and user.active


def authenticate_stream(
    token: str = Depends(oauth2_scheme),
    factory: SessionFactory = Depends(get_session_factory),  # noqa: B008
) -> StreamUser:
    """Mismas reglas que get_current_user, sin retener la sesión."""
    payload = decode_access_token(token)  # 401 si es inválido o venció
    sub = payload.get("sub")
    exp = payload.get("exp")
    if sub is None or exp is None:
        raise UnauthorizedError("Token inválido.")
    id_user = int(sub)
    if not _user_is_active(factory, id_user):
        raise UnauthorizedError("El usuario del token ya no existe o está inactivo.")
    return StreamUser(
        subscriber=Subscriber(
            id_user=id_user, roles=frozenset(payload.get("roles", []))
        ),
        expires_at=datetime.fromtimestamp(exp, tz=UTC),
    )


@router.get(
    "/stream",
    response_class=StreamingResponse,
    responses={
        200: {
            "content": {"text/event-stream": {}},
            "description": "Stream SSE con los eventos que el rol del usuario puede "
            "recibir (ready, orders.changed, resync, reconnect).",
        }
    },
)
async def stream_events(
    request: Request,
    user: StreamUser = Depends(authenticate_stream),  # noqa: B008
    factory: SessionFactory = Depends(get_session_factory),  # noqa: B008
):
    id_user = user.subscriber.id_user
    return StreamingResponse(
        event_stream(
            broker,
            user.subscriber,
            expires_at=user.expires_at,
            heartbeat=settings.REALTIME_HEARTBEAT_SECONDS,
            is_disconnected=request.is_disconnected,
            still_active=lambda: _user_is_active(factory, id_user),
        ),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            # Que ningún proxy agrupe los eventos en bloques
            "X-Accel-Buffering": "no",
        },
    )
