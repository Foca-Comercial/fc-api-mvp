import enum


class OrderChangeAction(str, enum.Enum):
    """Qué le pasó a los pedidos de un evento `orders.changed` (informativo:
    el frontend vuelve a cargar su vista con cualquiera)."""

    CREATED = "created"  # pedido individual o pedidos de una ruta
    UPDATED = "updated"  # PATCH: domiciliario, hora, día, pago, factura, observación
    ITEMS_UPDATED = "items_updated"  # PUT /items-order
    DISPATCHED = "dispatched"  # individual o múltiple
    DELIVERED = "delivered"
    CANCELLED = "cancelled"
