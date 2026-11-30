from fastapi import Depends
from sqlalchemy.orm import Session

from app.api.dependencies import CurrentUser, get_current_user
from app.api.routers.auth.secured_router import SecuredRouter
from app.db.database import get_db
from app.schemas.coreModule.driver_order_schema import DriverOrderDetail, DriverOrderRow
from app.services.coreModule.driver_orders_service import driver_orders_service

# Vista del domiciliario (VENDEDOR): solo SUS pedidos de hoy, sin importar el id que
# envíe (un pedido de otro responde 404). El ADMINISTRADOR pasa por el bypass, pero
# solo vería los pedidos asignados a él mismo.
router = SecuredRouter(prefix="/drivers/me/orders", tags=["Driver orders"])

SELLER = ["VENDEDOR"]


# Sus pedidos de hoy despachados (por entregar) y entregados
@router.get("", response_model=list[DriverOrderRow], roles=SELLER)
def list_my_orders(
    db: Session = Depends(get_db),  # noqa: B008
    current: CurrentUser = Depends(get_current_user),  # noqa: B008
):
    return driver_orders_service.list_today(db, id_user=current.user.id_user)


@router.get("/{order_id}", response_model=DriverOrderDetail, roles=SELLER)
def get_my_order(
    order_id: int,
    db: Session = Depends(get_db),  # noqa: B008
    current: CurrentUser = Depends(get_current_user),  # noqa: B008
):
    return driver_orders_service.get_today(
        db, id_user=current.user.id_user, id_order=order_id
    )


# Lo marca como entregado con la hora actual (Bogotá). Solo desde DISPATCHED.
@router.post("/{order_id}/deliver", response_model=DriverOrderDetail, roles=SELLER)
def deliver_my_order(
    order_id: int,
    db: Session = Depends(get_db),  # noqa: B008
    current: CurrentUser = Depends(get_current_user),  # noqa: B008
):
    return driver_orders_service.deliver(
        db, id_user=current.user.id_user, id_order=order_id
    )
