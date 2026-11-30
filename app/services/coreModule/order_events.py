"""Eventos en tiempo real de los pedidos (`orders.changed`).

El OrderService los publica ANTES de su commit (ver
app/core/realtime/publisher.py). El navegador recibe:

    {"action": "dispatched", "ids": [12, 13], "dates": ["2026-11-26"]}

- `ids`: pedidos afectados.
- `dates`: días de entrega afectados (dos si el pedido se reprogramó: el de
  origen y el de destino). Cada vista recarga solo si está viendo uno de esos
  días.

Para el servidor (nunca llega al navegador) el evento lleva en su `scope` los
`driver_user_ids`: el id_user de los domiciliarios de esos pedidos, incluido el
anterior si se reasignó. Con eso la regla de audiencia
(app/core/realtime/audience.py) le manda a cada domiciliario solo los eventos
de sus pedidos.
"""

from collections.abc import Iterable
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.realtime import publisher
from app.core.realtime.audience import DRIVER_USER_IDS
from app.core.realtime.events import RealtimeEvent
from app.models.coreModule.order import Order
from app.models.coreModule.user_vehicle import UserVehicle
from app.models.securityModule.user_role import UserRole
from app.utils.enums.order_change_action import OrderChangeAction
from app.utils.enums.realtime_event_type import RealtimeEventType


def orders_changed_event(
    action: OrderChangeAction,
    orders: Iterable[Order],
    *,
    extra_dates: Iterable[date] = (),
    driver_user_ids: Iterable[int] = (),
) -> RealtimeEvent:
    orders = list(orders)
    dates = {o.delivery_date for o in orders} | set(extra_dates)
    drivers = sorted(set(driver_user_ids))
    return RealtimeEvent(
        type=RealtimeEventType.ORDERS_CHANGED.value,
        data={
            "action": action.value,
            "ids": sorted(o.id_order for o in orders),
            "dates": sorted(d.isoformat() for d in dates),
        },
        scope={DRIVER_USER_IDS: drivers} if drivers else {},
    )


def publish_orders_changed(
    db: Session,
    action: OrderChangeAction,
    orders: Iterable[Order],
    *,
    extra_dates: Iterable[date] = (),
    extra_user_vehicles: Iterable[int | None] = (),
) -> None:
    """Llamar después de las validaciones y antes del commit del servicio.

    `extra_user_vehicles`: asignaciones que también deben enterarse además de las
    que tienen los pedidos ahora (p. ej. la nueva al reasignar el domiciliario).
    """
    orders = list(orders)
    user_vehicles = {o.id_user_vehicle for o in orders} | set(extra_user_vehicles)
    publisher.publish(
        db,
        orders_changed_event(
            action,
            orders,
            extra_dates=extra_dates,
            driver_user_ids=_driver_user_ids(db, user_vehicles),
        ),
    )


def _driver_user_ids(db: Session, user_vehicles: set[int | None]) -> list[int]:
    """id_user de los domiciliarios de esas asignaciones (una consulta)."""
    ids = [i for i in user_vehicles if i is not None]
    if not ids:
        return []
    stmt = (
        select(UserRole.id_user)
        .join(UserVehicle, UserVehicle.id_user_role == UserRole.id_user_role)
        .where(UserVehicle.id_user_vehicle.in_(ids))
        .distinct()
    )
    return list(db.scalars(stmt).all())
