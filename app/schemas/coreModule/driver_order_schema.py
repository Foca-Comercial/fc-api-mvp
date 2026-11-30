"""Vista del domiciliario: sus pedidos de hoy (/drivers/me/orders).

Solo lo que necesita para entregar: cliente (nombre, dirección, teléfono, barrio
y zona), productos, total y cómo paga. Nada de auditoría ni de otros
domiciliarios.
"""

from datetime import time
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.utils.enums.invoice_type import InvoiceType
from app.utils.enums.order_state import OrderState
from app.utils.enums.payment_method import PaymentMethod


class DriverOrderRow(BaseModel):
    id_order: int
    purchase_order: str
    state: OrderState = Field(..., description="DISPATCHED (por entregar) o DELIVERED")
    estimated_delivery: time | None
    dispatch_time: time | None
    delivery_time: time | None = Field(None, description="Hora en que lo entregó")

    client_name: str
    client_address: str | None
    client_phone: str | None
    neighborhood_name: str
    zone_name: str

    products: str = Field(..., description='"2 × BOLSA HIELO 2KG, 1 × BOTELLON"')
    total_quantity: int
    order_total: Decimal | None
    payment_method: PaymentMethod = Field(
        ..., description="Efectivo: cobra al entregar"
    )
    invoice_type: InvoiceType
    observations: str | None

    model_config = ConfigDict(from_attributes=True)


class DriverOrderItem(BaseModel):
    product_code: str
    product_name: str
    cant: int
    unit_price: Decimal
    subtotal: Decimal

    model_config = ConfigDict(from_attributes=True)


class DriverOrderDetail(DriverOrderRow):
    items: list[DriverOrderItem]
