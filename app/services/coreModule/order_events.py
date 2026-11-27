"""Eventos en tiempo real de los pedidos (`orders.changed`).

El OrderService los publica ANTES de su commit (ver
app/core/realtime/publisher.py). El navegador recibe:

    {"action": "dispatched", "ids": [12, 13], "dates": ["2026-11-26"]}

- `ids`: pedidos afectados.
- `dates`: días de entrega afectados (dos si el pedido se reprogramó: el de
  origen y el de destino). El tablero recarga solo si está viendo uno de esos
  días.

Lo que puede recibir cada rol se decide en app/core/realtime/audience.py.
Cuando exista la vista del domiciliario, su regla filtrará por el `scope` que
se arme aquí (p. ej. el id_user de los domiciliarios de los pedidos).
"""

from collections.abc import Iterable
from datetime import date

from sqlalchemy.orm import Session

from app.core.realtime import publisher
from app.core.realtime.events import RealtimeEvent
from app.models.coreModule.order import Order
from app.utils.enums.order_change_action import OrderChangeAction
from app.utils.enums.realtime_event_type import RealtimeEventType


def orders_changed_event(
    action: OrderChangeAction,
    orders: Iterable[Order],
    *,
    extra_dates: Iterable[date] = (),
) -> RealtimeEvent:
    orders = list(orders)
    dates = {o.delivery_date for o in orders} | set(extra_dates)
    return RealtimeEvent(
        type=RealtimeEventType.ORDERS_CHANGED.value,
        data={
            "action": action.value,
            "ids": sorted(o.id_order for o in orders),
            "dates": sorted(d.isoformat() for d in dates),
        },
    )


def publish_orders_changed(
    db: Session,
    action: OrderChangeAction,
    orders: Iterable[Order],
    *,
    extra_dates: Iterable[date] = (),
) -> None:
    """Llamar después de las validaciones y antes del commit del servicio."""
    publisher.publish(db, orders_changed_event(action, orders, extra_dates=extra_dates))
