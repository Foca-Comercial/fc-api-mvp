"""Vista del domiciliario: sus pedidos de hoy y marcarlos como entregados.

- Solo ve los pedidos del día (Bogotá) asignados a cualquiera de sus asignaciones
  (vehículos), ya despachados (por entregar) o entregados. Los pendientes siguen en
  la empresa y los cancelados no salen.
- Un pedido que no es suyo (o no es de hoy) responde 404, igual que si no
  existiera: no revela pedidos de otros.
- Entregar reutiliza OrderService.deliver_order (la misma transición, hora de
  Bogotá y evento en tiempo real), que valida la propiedad con la fila bloqueada.
- Buscar por cliente y filtrar por zona se hace en el navegador: el día de un
  domiciliario es una lista corta.
"""

from sqlalchemy.orm import Session

from app.core.timezone import today_bogota
from app.repositories.coreModule.order_repository import order_repository
from app.schemas.coreModule.driver_order_schema import (
    DriverOrderDetail,
    DriverOrderItem,
    DriverOrderRow,
)
from app.services.coreModule.order_service import order_service
from app.utils.exceptions.business_exceptions import EntityNotFoundError


class DriverOrdersService:
    def list_today(self, db: Session, *, id_user: int) -> list[DriverOrderRow]:
        rows = order_repository.get_driver_day_orders(db, id_user, today_bogota())
        return [DriverOrderRow.model_validate(row) for row in rows]

    def get_today(
        self, db: Session, *, id_user: int, id_order: int
    ) -> DriverOrderDetail:
        rows = order_repository.get_driver_day_orders(
            db, id_user, today_bogota(), id_order=id_order
        )
        if not rows:
            raise EntityNotFoundError("Pedido", id_order)
        items = [
            DriverOrderItem.model_validate(item)
            for item in order_repository.get_order_items(db, id_order)
        ]
        row = DriverOrderRow.model_validate(rows[0])
        return DriverOrderDetail(**row.model_dump(), items=items)

    def deliver(self, db: Session, *, id_user: int, id_order: int) -> DriverOrderDetail:
        order_service.deliver_order(db, id_order, id_user_driver=id_user)
        return self.get_today(db, id_user=id_user, id_order=id_order)


driver_orders_service = DriverOrdersService()
