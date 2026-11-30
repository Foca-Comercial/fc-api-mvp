"""Vista del domiciliario (/drivers/me/orders): solo sus pedidos de hoy, ya
despachados o entregados, y marcarlos como entregados. Un pedido ajeno responde
404 (no se revela)."""

from datetime import timedelta

import pytest
from sqlalchemy import text

from app.api.dependencies import CurrentUser, get_current_user
from app.main import app
from app.models.coreModule.order import Order
from app.models.securityModule.user import User
from app.utils.enums.order_state import OrderState
from tests.helpers import API, item

URL = f"{API}/drivers/me/orders"


def _today(db):
    return db.scalar(text("SELECT (now() AT TIME ZONE 'America/Bogota')::date"))


def _as(user: User, *roles: str) -> None:
    app.dependency_overrides[get_current_user] = lambda: CurrentUser(
        user=user, roles=list(roles)
    )


@pytest.fixture()
def driver_user(db, data) -> User:
    """El usuario dueño de data.user_vehicle (código 99)."""
    return db.get(User, data.user_vehicle.user_role.id_user)


@pytest.fixture()
def manager(client, data):
    """Vuelve a operar como el gestor (crear y despachar pedidos)."""
    return lambda: _as(data.taker, "GESTOR_COMERCIAL")


@pytest.fixture()
def as_driver(client, driver_user):
    return lambda: _as(driver_user, "VENDEDOR")


@pytest.fixture()
def dispatched(client, create_order, data, manager):
    """Crea un pedido de hoy asignado al domiciliario y lo despacha (como gestor)."""

    def _make(**extra) -> dict:
        manager()
        extra.setdefault("id_user_vehicle", data.user_vehicle.id_user_vehicle)
        order = create_order(**extra)
        response = client.post(f"{API}/orders/{order['id_order']}/dispatch")
        assert response.status_code == 200, response.text
        return order

    return _make


# --- Listado ---------------------------------------------------------------------


def test_lista_sus_pedidos_despachados_y_entregados_de_hoy(
    client, create_order, data, dispatched, default_seller, manager, as_driver, db
):
    mine = dispatched()
    delivered = dispatched()
    client.post(f"{API}/orders/{delivered['id_order']}/deliver")
    # No entran: pendiente suyo, de otro domiciliario, sin domiciliario, de otro día
    create_order(id_user_vehicle=data.user_vehicle.id_user_vehicle)
    dispatched(id_user_vehicle=default_seller.id_user_vehicle)
    dispatched(id_user_vehicle=None)
    tomorrow = (_today(db) + timedelta(days=1)).isoformat()
    create_order(
        id_user_vehicle=data.user_vehicle.id_user_vehicle, delivery_date=tomorrow
    )

    as_driver()
    response = client.get(URL)

    assert response.status_code == 200, response.text
    rows = response.json()
    assert [r["id_order"] for r in rows] == [mine["id_order"], delivered["id_order"]]
    assert [r["state"] for r in rows] == ["DISPATCHED", "DELIVERED"]


def test_la_fila_trae_lo_necesario_para_entregar(
    client, data, db, dispatched, as_driver
):
    data.client.address = "CALLE 1 # 2-3"
    data.client.phone = "3001234567"
    db.commit()
    order = dispatched(
        items=[item(data.products[0], 2), item(data.products[2], 1)],
        observations="Timbre dañado",
    )

    as_driver()
    (row,) = client.get(URL).json()

    assert row["purchase_order"] == order["purchase_order"]
    assert row["client_name"] == "CLIENTE REGISTRADO"
    assert (row["client_address"], row["client_phone"]) == (
        "CALLE 1 # 2-3",
        "3001234567",
    )
    assert (row["neighborhood_name"], row["zone_name"]) == ("BARRIO TEST", "ZONA TEST")
    assert "2 × BOLSA HIELO 2KG" in row["products"]
    assert "1 × BOTELLON AGUA" in row["products"]
    assert row["total_quantity"] == 3
    assert row["payment_method"] == "CASH"
    assert row["observations"] == "Timbre dañado"
    assert row["dispatch_time"] is not None and row["delivery_time"] is None


def test_sin_pedidos_lista_vacia(client, as_driver):
    as_driver()
    assert client.get(URL).json() == []


def test_otros_roles_no_acceden(client):
    # El cliente de pruebas opera como GESTOR_COMERCIAL
    assert client.get(URL).status_code == 403


# --- Detalle ---------------------------------------------------------------------


def test_detalle_con_productos(client, data, dispatched, as_driver):
    order = dispatched(items=[item(data.products[0], 2)])

    as_driver()
    response = client.get(f"{URL}/{order['id_order']}")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["id_order"] == order["id_order"]
    assert [(i["product_code"], i["cant"]) for i in body["items"]] == [("Z91", 2)]
    assert body["items"][0]["subtotal"] == body["order_total"]


def test_detalle_de_un_pedido_ajeno_es_404(
    client, create_order, dispatched, default_seller, as_driver
):
    other = dispatched(id_user_vehicle=default_seller.id_user_vehicle)
    pending = create_order()

    as_driver()

    assert client.get(f"{URL}/{other['id_order']}").status_code == 404
    assert client.get(f"{URL}/{pending['id_order']}").status_code == 404
    assert client.get(f"{URL}/999999").status_code == 404


# --- Entregar --------------------------------------------------------------------


def test_marca_como_entregado_con_la_hora(
    client, dispatched, as_driver, realtime_events
):
    order = dispatched()
    realtime_events.clear()

    as_driver()
    response = client.post(f"{URL}/{order['id_order']}/deliver")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["state"] == "DELIVERED"
    assert body["delivery_time"] is not None
    # Avisa en tiempo real (al tablero y al propio domiciliario)
    assert [e.data["action"] for e in realtime_events] == ["delivered"]


def test_no_entrega_dos_veces(client, dispatched, as_driver):
    order = dispatched()
    as_driver()
    client.post(f"{URL}/{order['id_order']}/deliver")

    response = client.post(f"{URL}/{order['id_order']}/deliver")

    assert response.status_code == 422
    assert response.json()["field"] == "state"


def test_no_entrega_un_pedido_pendiente(client, create_order, data, as_driver):
    order = create_order(id_user_vehicle=data.user_vehicle.id_user_vehicle)

    as_driver()
    response = client.post(f"{URL}/{order['id_order']}/deliver")

    assert response.status_code == 422


def test_no_entrega_un_pedido_ajeno(
    client, db, dispatched, default_seller, as_driver, realtime_events
):
    other = dispatched(id_user_vehicle=default_seller.id_user_vehicle)
    realtime_events.clear()

    as_driver()
    response = client.post(f"{URL}/{other['id_order']}/deliver")

    assert response.status_code == 404
    assert realtime_events == []
    db.expire_all()
    assert db.get(Order, other["id_order"]).state == OrderState.DISPATCHED


def test_reasignado_deja_de_ser_suyo(
    client, dispatched, default_seller, manager, as_driver
):
    order = dispatched()
    manager()
    client.patch(
        f"{API}/orders/{order['id_order']}",
        json={"id_user_vehicle": default_seller.id_user_vehicle},
    )

    as_driver()

    assert client.get(URL).json() == []
    assert client.post(f"{URL}/{order['id_order']}/deliver").status_code == 404
