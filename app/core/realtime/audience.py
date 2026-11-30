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

# Clave del scope con el id_user de los domiciliarios de los pedidos del evento
DRIVER_USER_IDS = "driver_user_ids"


def roles(*allowed: RoleName) -> AudienceRule:
    """Regla: lo reciben los usuarios con alguno de estos roles."""

    def rule(subscriber: Subscriber, event: RealtimeEvent) -> bool:
        return subscriber.has_any_role(*allowed)

    return rule


def any_of(*rules: AudienceRule) -> AudienceRule:
    """Regla: basta con que se cumpla una."""

    def rule(subscriber: Subscriber, event: RealtimeEvent) -> bool:
        return any(r(subscriber, event) for r in rules)

    return rule


def own_driver_events(subscriber: Subscriber, event: RealtimeEvent) -> bool:
    """El domiciliario (VENDEDOR) recibe solo los eventos de sus pedidos: los que
    traen su id_user en el scope `driver_user_ids` (lo arma order_events.py)."""
    return subscriber.has_any_role(RoleName.SELLER) and subscriber.id_user in (
        event.scope.get(DRIVER_USER_IDS) or []
    )


AUDIENCE_RULES: dict[str, AudienceRule] = {
    # Tablero de despachos (GESTOR_COMERCIAL) y vista del domiciliario (sus pedidos)
    RealtimeEventType.ORDERS_CHANGED.value: any_of(
        roles(RoleName.COMMERCIAL_MANAGER), own_driver_events
    ),
}


def can_receive(subscriber: Subscriber, event: RealtimeEvent) -> bool:
    if RoleName.ADMIN.value in subscriber.roles:
        return True
    if event.type == RealtimeEventType.RESYNC.value:
        return True
    rule = AUDIENCE_RULES.get(event.type)
    return rule is not None and rule(subscriber, event)
