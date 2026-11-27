"""Evento del tiempo real: lo que viaja de un servicio a los navegadores.

Viaja por NOTIFY de PostgreSQL como JSON (máx. 8000 bytes) y llega al
navegador como un evento SSE. Tiene dos partes:

- `data`: lo que recibe el navegador. Solo lo necesario para decidir si
  recargar (ids, días); nunca datos de clientes ni montos: el navegador vuelve
  a pedir su vista a los endpoints de siempre, con sus permisos.
- `scope`: solo para el servidor (decidir quién lo recibe; ver audience.py).
  Nunca se envía al navegador.

Sin dependencias de la BD ni de FastAPI (lo usan el oyente y el stream).
"""

import json
from dataclasses import dataclass, field
from typing import Any

from app.utils.enums.realtime_event_type import RealtimeEventType


@dataclass(frozen=True)
class RealtimeEvent:
    type: str
    data: dict[str, Any] = field(default_factory=dict)
    scope: dict[str, Any] = field(default_factory=dict)

    def to_payload(self) -> str:
        """JSON compacto para pg_notify."""
        return json.dumps(
            {"type": self.type, "data": self.data, "scope": self.scope},
            separators=(",", ":"),
            default=str,  # date -> "AAAA-MM-DD"
        )

    @classmethod
    def from_payload(cls, payload: str) -> "RealtimeEvent":
        raw = json.loads(payload)
        if not isinstance(raw, dict) or not isinstance(raw.get("type"), str):
            # ValueError (como json.JSONDecodeError): el oyente descarta ambos igual
            raise ValueError("Evento sin tipo")  # noqa: TRY004
        return cls(
            type=raw["type"],
            data=raw.get("data") or {},
            scope=raw.get("scope") or {},
        )

    def to_client_json(self) -> str:
        """Lo que va en el `data:` del evento SSE (sin el scope)."""
        return json.dumps(self.data, separators=(",", ":"), default=str)


RESYNC_EVENT = RealtimeEvent(type=RealtimeEventType.RESYNC.value)
