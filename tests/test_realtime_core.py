"""Núcleo del tiempo real sin BD: evento, reglas de audiencia, broker y stream SSE."""

import asyncio
from datetime import UTC, datetime, timedelta

from app.core.realtime import broker as broker_module
from app.core.realtime.audience import Subscriber, can_receive
from app.core.realtime.broker import EventBroker
from app.core.realtime.events import RESYNC_EVENT, RealtimeEvent
from app.core.realtime.sse import event_stream
from app.utils.enums.realtime_event_type import RealtimeEventType

ORDERS = RealtimeEventType.ORDERS_CHANGED.value

MANAGER = Subscriber(id_user=1, roles=frozenset({"GESTOR_COMERCIAL"}))
ADMIN = Subscriber(id_user=2, roles=frozenset({"ADMINISTRADOR"}))
SELLER = Subscriber(id_user=3, roles=frozenset({"VENDEDOR"}))
NO_ROLES = Subscriber(id_user=4, roles=frozenset())


def orders_event(**data) -> RealtimeEvent:
    return RealtimeEvent(type=ORDERS, data={"action": "created", **data})


# ---------------------------------------------------------------------------
# Evento
# ---------------------------------------------------------------------------
def test_event_roundtrip_and_client_json_hides_scope():
    event = RealtimeEvent(type=ORDERS, data={"ids": [1]}, scope={"id_users": [9]})
    assert RealtimeEvent.from_payload(event.to_payload()) == event
    assert event.to_client_json() == '{"ids":[1]}'  # el scope nunca sale


def test_event_from_invalid_payload():
    for payload in ("no es json", "[]", '{"data": {}}'):
        try:
            RealtimeEvent.from_payload(payload)
        except ValueError:
            continue
        raise AssertionError(f"debió fallar: {payload}")


# ---------------------------------------------------------------------------
# Audiencia
# ---------------------------------------------------------------------------
def test_orders_events_reach_manager_and_admin_only():
    event = orders_event()
    assert can_receive(MANAGER, event)
    assert can_receive(ADMIN, event)
    assert not can_receive(SELLER, event)
    assert not can_receive(NO_ROLES, event)


def test_event_without_rule_reaches_admin_only():
    event = RealtimeEvent(type="algo.nuevo")
    assert can_receive(ADMIN, event)
    assert not can_receive(MANAGER, event)


def test_resync_reaches_everyone():
    for subscriber in (MANAGER, ADMIN, SELLER, NO_ROLES):
        assert can_receive(subscriber, RESYNC_EVENT)


# ---------------------------------------------------------------------------
# Broker
# ---------------------------------------------------------------------------
def test_broker_filters_by_role_and_unsubscribes():
    async def scenario():
        broker = EventBroker()
        manager = broker.subscribe(MANAGER)
        seller = broker.subscribe(SELLER)
        assert broker.connections == 2

        broker.dispatch(orders_event(ids=[7]))
        await asyncio.sleep(0)  # call_soon_threadsafe entrega en la siguiente vuelta
        assert (await manager.get()).data["ids"] == [7]
        assert seller.queue.empty()

        broker.unsubscribe(manager)
        broker.dispatch(orders_event(ids=[8]))
        await asyncio.sleep(0)
        assert manager.queue.empty()
        assert broker.connections == 1

    asyncio.run(scenario())


def test_broker_dispatch_from_another_thread():
    async def scenario():
        broker = EventBroker()
        subscription = broker.subscribe(MANAGER)
        await asyncio.to_thread(broker.dispatch, orders_event(ids=[1]))
        event = await asyncio.wait_for(subscription.get(), timeout=1)
        assert event.data["ids"] == [1]

    asyncio.run(scenario())


def test_full_queue_is_replaced_by_resync(monkeypatch):
    monkeypatch.setattr(broker_module, "QUEUE_SIZE", 3)

    async def scenario():
        broker = EventBroker()
        subscription = broker.subscribe(MANAGER)
        for i in range(5):
            broker.dispatch(orders_event(ids=[i]))
        await asyncio.sleep(0)
        events = []
        while not subscription.queue.empty():
            events.append(subscription.queue.get_nowait())
        # Se perdieron eventos: el navegador recibe un RESYNC y recarga
        assert RESYNC_EVENT in events
        assert len(events) <= 3

    asyncio.run(scenario())


# ---------------------------------------------------------------------------
# Stream SSE
# ---------------------------------------------------------------------------
async def collect(stream, stop_after: int) -> list[str]:
    chunks = []
    async for chunk in stream:
        chunks.append(chunk)
        if len(chunks) >= stop_after:
            await stream.aclose()
            break
    return chunks


def future(seconds: float) -> datetime:
    return datetime.now(UTC) + timedelta(seconds=seconds)


def test_stream_starts_with_retry_and_ready_and_sends_allowed_events():
    async def scenario():
        broker = EventBroker()
        stream = event_stream(broker, MANAGER, expires_at=future(60), heartbeat=5)
        assert (await anext(stream)).startswith("retry: ")
        assert await anext(stream) == "event: ready\ndata: {}\n\n"

        broker.dispatch(RealtimeEvent(type="solo.admin"))  # el gestor no lo recibe
        broker.dispatch(orders_event(ids=[5], dates=["2026-11-26"]))
        chunk = await asyncio.wait_for(anext(stream), timeout=1)
        assert chunk == (
            "event: orders.changed\n"
            'data: {"action":"created","ids":[5],"dates":["2026-11-26"]}\n\n'
        )
        await stream.aclose()
        assert broker.connections == 0  # al cerrar se desuscribe

    asyncio.run(scenario())


def test_stream_sends_ping_without_events():
    async def scenario():
        stream = event_stream(
            EventBroker(), MANAGER, expires_at=future(60), heartbeat=0.05
        )
        chunks = await collect(stream, stop_after=3)
        assert chunks[2] == ": ping\n\n"

    asyncio.run(scenario())


def test_stream_asks_to_reconnect_when_token_expires():
    async def scenario():
        broker = EventBroker()
        stream = event_stream(broker, MANAGER, expires_at=future(0.1), heartbeat=5)
        chunks = [chunk async for chunk in stream]
        assert chunks[-1].startswith("event: reconnect\n")
        assert broker.connections == 0

    asyncio.run(scenario())


def test_stream_ends_when_client_disconnects():
    async def scenario():
        async def gone() -> bool:
            return True

        broker = EventBroker()
        stream = event_stream(
            broker, MANAGER, expires_at=future(60), heartbeat=0.05, is_disconnected=gone
        )
        chunks = [chunk async for chunk in stream]
        assert len(chunks) == 2  # retry + ready, sin pings
        assert broker.connections == 0

    asyncio.run(scenario())


def test_stream_ends_when_user_is_deactivated():
    async def scenario():
        stream = event_stream(
            EventBroker(),
            MANAGER,
            expires_at=future(60),
            heartbeat=0.05,
            still_active=lambda: False,
            active_check_seconds=0,
        )
        chunks = [chunk async for chunk in stream]
        assert len(chunks) == 2

    asyncio.run(scenario())


def test_stream_keeps_going_if_active_check_fails():
    def broken() -> bool:
        raise RuntimeError("BD caída")

    async def scenario():
        stream = event_stream(
            EventBroker(),
            MANAGER,
            expires_at=future(60),
            heartbeat=0.05,
            still_active=broken,
            active_check_seconds=0,
        )
        chunks = await collect(stream, stop_after=3)
        assert chunks[2] == ": ping\n\n"

    asyncio.run(scenario())


# ---------------------------------------------------------------------------
# Audiencia del domiciliario (VENDEDOR): solo los eventos de sus pedidos
# ---------------------------------------------------------------------------
def test_seller_receives_only_events_of_his_orders():
    seller = Subscriber(id_user=3, roles=frozenset({"VENDEDOR"}))
    mine = RealtimeEvent(type=ORDERS, scope={"driver_user_ids": [3, 8]})
    other = RealtimeEvent(type=ORDERS, scope={"driver_user_ids": [8]})
    no_driver = RealtimeEvent(type=ORDERS)
    assert can_receive(seller, mine)
    assert not can_receive(seller, other)
    assert not can_receive(seller, no_driver)
    # El gestor recibe todos; un usuario sin rol VENDEDOR no entra por el scope
    assert can_receive(MANAGER, other)
    assert not can_receive(
        NO_ROLES, RealtimeEvent(type=ORDERS, scope={"driver_user_ids": [4]})
    )
