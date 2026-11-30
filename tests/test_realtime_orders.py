"""Tiempo real: el OrderService publica `orders.changed` en cada cambio del
tablero (creación, transiciones, PATCH y edición de productos), y no publica
nada cuando la operación falla."""

from datetime import time, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import text

from app.models.coreModule.client_route import ClientRoute
from app.models.coreModule.special_customer_price import SpecialCustomerPrice
from app.models.parametersModule.route import Route
from tests.helpers import API, item

ORDERS_CHANGED = "orders.changed"


def _today(db):
    return db.scalar(text("SELECT (now() AT TIME ZONE 'America/Bogota')::date"))


def _only_event(events, action: str):
    assert len(events) == 1, events
    event = events[0]
    assert event.type == ORDERS_CHANGED
    assert event.data["action"] == action
    # El scope (solo servidor) a lo sumo trae los domiciliarios de los pedidos
    assert set(event.scope) <= {"driver_user_ids"}
    assert "driver_user_ids" not in event.to_client_json()
    return event.data


# --- Creación ------------------------------------------------------------------


def test_crear_pedido_cliente_existente_publica_created(
    client, data, db, realtime_events
):
    response = client.post(
        f"{API}/orders/existing-client",
        json={"id_client": data.client.id_client, "items": [item(data.products[0], 1)]},
    )
    assert response.status_code == 201, response.text
    payload = _only_event(realtime_events, "created")
    assert payload["ids"] == [response.json()["id_order"]]
    assert payload["dates"] == [_today(db).isoformat()]


def test_crear_pedido_cliente_nuevo_publica_created(client, data, realtime_events):
    response = client.post(
        f"{API}/orders/new-client",
        json={
            "client": {
                "name": "Cliente de paso",
                "id_neighborhood": data.neighborhood.id_neighborhood,
            },
            "items": [item(data.products[0], 1)],
        },
    )
    assert response.status_code == 201, response.text
    assert _only_event(realtime_events, "created")["ids"] == [
        response.json()["id_order"]
    ]


def test_pedido_programado_publica_su_dia_de_entrega(client, data, db, realtime_events):
    target = _today(db) + timedelta(days=3)
    response = client.post(
        f"{API}/orders/existing-client",
        json={
            "id_client": data.client.id_client,
            "delivery_date": target.isoformat(),
            "items": [item(data.products[0], 1)],
        },
    )
    assert response.status_code == 201, response.text
    assert _only_event(realtime_events, "created")["dates"] == [target.isoformat()]


def test_crear_pedido_invalido_no_publica(client, data, realtime_events):
    response = client.post(
        f"{API}/orders/existing-client",
        json={
            "id_client": data.client.id_client,
            "items": [item(data.products[0], 1), item(data.products[0], 2)],
        },
    )
    assert response.status_code == 422
    assert realtime_events == []


@pytest.fixture()
def route_today(db, data):
    """Ruta activa de hoy con data.client y precio especial en el producto 0."""
    route = Route(
        name="RUTA TIEMPO REAL",
        days_week=[_today(db).isoweekday()],
        departure_time=time(6, 0),
    )
    db.add(route)
    db.flush()
    db.add_all(
        [
            ClientRoute(id_route=route.id_route, id_client=data.client.id_client),
            SpecialCustomerPrice(
                id_client=data.client.id_client,
                id_product=data.products[0].id_product,
                agreed_price=Decimal("2500.00"),
            ),
        ]
    )
    db.commit()
    return route


def test_pedidos_de_ruta_publican_un_solo_evento(
    client, data, route_today, realtime_events
):
    response = client.post(
        f"{API}/orders/routes/{route_today.id_route}",
        json={
            "orders": [
                {
                    "id_client": data.client.id_client,
                    "items": [{"id_product": data.products[0].id_product, "cant": 3}],
                }
            ]
        },
    )
    assert response.status_code == 201, response.text
    created_ids = [o["id_order"] for o in response.json()["orders"]]
    assert _only_event(realtime_events, "created")["ids"] == created_ids


# --- Transiciones de estado ----------------------------------------------------


def test_despachar_publica_dispatched(client, create_order, realtime_events):
    order = create_order()
    realtime_events.clear()
    response = client.post(f"{API}/orders/{order['id_order']}/dispatch")
    assert response.status_code == 200, response.text
    assert _only_event(realtime_events, "dispatched")["ids"] == [order["id_order"]]


def test_despachar_dos_veces_no_publica_la_segunda(
    client, create_order, realtime_events
):
    order = create_order()
    client.post(f"{API}/orders/{order['id_order']}/dispatch")
    realtime_events.clear()
    response = client.post(f"{API}/orders/{order['id_order']}/dispatch")
    assert response.status_code == 422
    assert realtime_events == []


def test_despacho_multiple_publica_un_evento_con_todos(
    client, create_order, realtime_events
):
    ids = [create_order()["id_order"] for _ in range(3)]
    realtime_events.clear()
    response = client.post(f"{API}/orders/dispatch-batch", json={"ids": ids})
    assert response.status_code == 200, response.text
    assert _only_event(realtime_events, "dispatched")["ids"] == sorted(ids)


def test_despacho_multiple_fallido_no_publica(client, create_order, realtime_events):
    first = create_order()["id_order"]
    second = create_order()["id_order"]
    client.post(f"{API}/orders/{second}/dispatch")
    realtime_events.clear()
    response = client.post(
        f"{API}/orders/dispatch-batch", json={"ids": [first, second]}
    )
    assert response.status_code == 422
    assert realtime_events == []


def test_entregar_publica_delivered(client, create_order, realtime_events):
    order = create_order()
    client.post(f"{API}/orders/{order['id_order']}/dispatch")
    realtime_events.clear()
    response = client.post(f"{API}/orders/{order['id_order']}/deliver")
    assert response.status_code == 200, response.text
    assert _only_event(realtime_events, "delivered")["ids"] == [order["id_order"]]


def test_cancelar_publica_cancelled(client, create_order, realtime_events):
    order = create_order()
    realtime_events.clear()
    response = client.post(
        f"{API}/orders/{order['id_order']}/cancel",
        json={"cancel_reason": "CLIENT_ABSENT"},
    )
    assert response.status_code == 200, response.text
    assert _only_event(realtime_events, "cancelled")["ids"] == [order["id_order"]]


# --- Ediciones -----------------------------------------------------------------


def test_patch_publica_updated(client, create_order, data, realtime_events):
    order = create_order()
    realtime_events.clear()
    response = client.patch(
        f"{API}/orders/{order['id_order']}",
        json={"id_user_vehicle": data.user_vehicle.id_user_vehicle},
    )
    assert response.status_code == 200, response.text
    payload = _only_event(realtime_events, "updated")
    assert payload["ids"] == [order["id_order"]]
    assert payload["dates"] == [order["delivery_date"]]


def test_reprogramar_publica_dia_de_origen_y_destino(
    client, create_order, db, realtime_events
):
    order = create_order()
    target = (_today(db) + timedelta(days=2)).isoformat()
    realtime_events.clear()
    response = client.patch(
        f"{API}/orders/{order['id_order']}", json={"delivery_date": target}
    )
    assert response.status_code == 200, response.text
    assert _only_event(realtime_events, "updated")["dates"] == sorted(
        [order["delivery_date"], target]
    )


def test_patch_rechazado_no_publica(client, create_order, realtime_events):
    order = create_order()
    client.post(f"{API}/orders/{order['id_order']}/dispatch")
    client.post(f"{API}/orders/{order['id_order']}/deliver")
    realtime_events.clear()
    response = client.patch(
        f"{API}/orders/{order['id_order']}", json={"observations": "tarde"}
    )
    assert response.status_code == 422
    assert realtime_events == []


def test_editar_productos_publica_items_updated(
    client, create_order, data, realtime_events
):
    order = create_order()
    detail = order["order_details"][0]
    realtime_events.clear()
    response = client.put(
        f"{API}/orders/{order['id_order']}/items-order",
        json={
            "items": [
                {
                    "id_order_detail": detail["id_order_detail"],
                    "id_product": detail["id_product"],
                    "cant": detail["cant"] + 1,
                    "unit_price": detail["unit_price"],
                }
            ]
        },
    )
    assert response.status_code == 200, response.text
    assert _only_event(realtime_events, "items_updated")["ids"] == [order["id_order"]]


def test_reenviar_los_mismos_productos_no_publica(
    client, create_order, realtime_events
):
    order = create_order()
    detail = order["order_details"][0]
    realtime_events.clear()
    response = client.put(
        f"{API}/orders/{order['id_order']}/items-order",
        json={
            "items": [
                {
                    "id_order_detail": detail["id_order_detail"],
                    "id_product": detail["id_product"],
                    "cant": detail["cant"],
                    "unit_price": detail["unit_price"],
                }
            ]
        },
    )
    assert response.status_code == 200, response.text
    assert realtime_events == []


# --- Domiciliarios afectados (scope del evento) ---------------------------------


def _driver_user_id(data) -> int:
    return data.user_vehicle.user_role.id_user


def test_pedido_sin_domiciliario_no_lleva_scope(client, create_order, realtime_events):
    create_order()
    assert realtime_events[0].scope == {}


def test_evento_lleva_al_domiciliario_del_pedido(
    client, create_order, data, realtime_events
):
    order = create_order(id_user_vehicle=data.user_vehicle.id_user_vehicle)
    realtime_events.clear()
    client.post(f"{API}/orders/{order['id_order']}/dispatch")
    assert realtime_events[0].scope == {"driver_user_ids": [_driver_user_id(data)]}


def test_reasignar_avisa_al_domiciliario_anterior_y_al_nuevo(
    client, create_order, data, default_seller, realtime_events
):
    order = create_order(id_user_vehicle=data.user_vehicle.id_user_vehicle)
    realtime_events.clear()
    response = client.patch(
        f"{API}/orders/{order['id_order']}",
        json={"id_user_vehicle": default_seller.id_user_vehicle},
    )
    assert response.status_code == 200, response.text
    assert realtime_events[0].scope == {
        "driver_user_ids": sorted(
            [_driver_user_id(data), default_seller.user_role.id_user]
        )
    }


def test_quitar_el_domiciliario_avisa_al_anterior(
    client, create_order, data, realtime_events
):
    order = create_order(id_user_vehicle=data.user_vehicle.id_user_vehicle)
    realtime_events.clear()
    response = client.patch(
        f"{API}/orders/{order['id_order']}", json={"id_user_vehicle": None}
    )
    assert response.status_code == 200, response.text
    assert realtime_events[0].scope == {"driver_user_ids": [_driver_user_id(data)]}
