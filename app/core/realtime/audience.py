"""Quién recibe cada evento del tiempo real (seguro por defecto).

El navegador no elige qué escuchar: abre una sola conexión y el servidor le
manda solo los eventos que su rol puede recibir. Mismo criterio que
SecuredRouter:

- ADMINISTRADOR recibe todo.
- RESYNC (del sistema) le llega a todos.
- Un tipo sin regla declarada solo le llega al ADMINISTRADOR.

Para abrir un tipo de evento a otro rol se declara su regla en AUDIENCE_RULES.
Una regla recibe el suscriptor y el evento, así puede filtrar por el `scope`
del evento (p. ej. el domiciliario solo recibirá los pedidos de sus
asignaciones, con el id_user que el servicio ponga en el scope).
"""

from collections.abc import Callable
from dataclasses import dataclass

from app.core.realtime.events import RealtimeEvent
from app.utils.enums.realtime_event_type import RealtimeEventType
from app.utils.enums.role_name import RoleName


@dataclass(frozen=True)
class Subscriber:
    """Usuario de una conexión del stream (lo arma el endpoint desde el JWT)."""

    id_user: int
    roles: frozenset[str]

    def has_any_role(self, *roles: RoleName) -> bool:
        return any(role.value in self.roles for role in roles)


AudienceRule = Callable[[Subscriber, RealtimeEvent], bool]


def roles(*allowed: RoleName) -> AudienceRule:
    """Regla: lo reciben los usuarios con alguno de estos roles."""

    def rule(subscriber: Subscriber, event: RealtimeEvent) -> bool:
        return subscriber.has_any_role(*allowed)

    return rule


AUDIENCE_RULES: dict[str, AudienceRule] = {
    # Tablero de despachos: lo opera el GESTOR_COMERCIAL
    RealtimeEventType.ORDERS_CHANGED.value: roles(RoleName.COMMERCIAL_MANAGER),
}


def can_receive(subscriber: Subscriber, event: RealtimeEvent) -> bool:
    if RoleName.ADMIN.value in subscriber.roles:
        return True
    if event.type == RealtimeEventType.RESYNC.value:
        return True
    rule = AUDIENCE_RULES.get(event.type)
    return rule is not None and rule(subscriber, event)
