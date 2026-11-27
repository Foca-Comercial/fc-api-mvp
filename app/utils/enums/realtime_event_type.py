import enum


class RealtimeEventType(str, enum.Enum):
    """Tipos de evento del tiempo real (nombre del `event:` en el stream SSE).

    Cada tipo nuevo necesita su regla de audiencia en
    app/core/realtime/audience.py; sin regla solo le llega al ADMINISTRADOR.
    """

    # Cambió uno o varios pedidos (se crearon, cambiaron de estado o se editaron)
    ORDERS_CHANGED = "orders.changed"
    # Del sistema, para todos: se pudieron perder eventos (el oyente se reconectó
    # a la BD o la cola de una conexión se llenó). El cliente vuelve a cargar.
    RESYNC = "resync"
