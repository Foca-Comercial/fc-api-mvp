"""Publicar un evento del tiempo real desde un servicio.

    publisher.publish(db, RealtimeEvent(type=..., data=...))
    db.commit()

`publish` ejecuta `pg_notify` en la MISMA transacción del cambio: PostgreSQL
solo entrega el aviso cuando esa transacción se confirma. Si el servicio
falla después y hace rollback, no sale ningún evento; nunca llega un aviso de
algo que no quedó guardado. Llamarlo siempre ANTES del commit (y después de
las validaciones). Funciona igual con varias instancias o workers: todos los
oyentes reciben el NOTIFY.

Se llama como `publisher.publish(...)` (no `from ... import publish`) para que
los tests puedan reemplazarlo.
"""

import logging

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.realtime.events import RealtimeEvent

logger = logging.getLogger(__name__)

CHANNEL = "fc_realtime"

# NOTIFY admite hasta 8000 bytes de payload; se deja margen
MAX_PAYLOAD_BYTES = 7500


def publish(db: Session, event: RealtimeEvent) -> None:
    payload = event.to_payload()
    if len(payload.encode()) > MAX_PAYLOAD_BYTES:
        # Demasiados ids (p. ej. una ruta enorme): se envía sin ellos. El
        # navegador recarga su vista igual con cualquier evento.
        event = RealtimeEvent(
            type=event.type,
            data={k: v for k, v in event.data.items() if k != "ids"},
            scope=event.scope,
        )
        payload = event.to_payload()
        if len(payload.encode()) > MAX_PAYLOAD_BYTES:
            logger.warning("Evento %s demasiado grande; no se publica", event.type)
            return
    db.execute(select(func.pg_notify(CHANNEL, payload)))
