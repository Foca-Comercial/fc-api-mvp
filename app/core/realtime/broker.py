"""Reparte los eventos a las conexiones SSE abiertas de este proceso.

El oyente (listener.py) corre en su propio hilo y llama `dispatch()`; cada
conexión SSE vive en el event loop de uvicorn y lee de su propia cola. Por eso
la entrega cruza de hilo con `loop.call_soon_threadsafe`.

- El filtro por rol (audience.py) se aplica aquí, antes de encolar: a la cola
  de un usuario solo llega lo que puede recibir.
- Cola acotada: si una conexión no lee (red lenta) y se llena, se vacía y se
  le deja un RESYNC; el navegador recarga y no se pierde nada. Así una conexión
  lenta no hace crecer la memoria.
"""

import asyncio
import logging
import threading
from dataclasses import dataclass, field

from app.core.realtime.audience import Subscriber, can_receive
from app.core.realtime.events import RESYNC_EVENT, RealtimeEvent

logger = logging.getLogger(__name__)

QUEUE_SIZE = 100


@dataclass(eq=False)
class Subscription:
    subscriber: Subscriber
    loop: asyncio.AbstractEventLoop
    queue: asyncio.Queue[RealtimeEvent] = field(
        default_factory=lambda: asyncio.Queue(maxsize=QUEUE_SIZE)
    )

    def offer(self, event: RealtimeEvent) -> None:
        """Encola un evento. Se ejecuta en el loop de la conexión."""
        try:
            self.queue.put_nowait(event)
        except asyncio.QueueFull:
            while not self.queue.empty():
                self.queue.get_nowait()
            self.queue.put_nowait(RESYNC_EVENT)

    async def get(self) -> RealtimeEvent:
        return await self.queue.get()


class EventBroker:
    def __init__(self) -> None:
        self._subscriptions: set[Subscription] = set()
        self._lock = threading.Lock()

    def subscribe(self, subscriber: Subscriber) -> Subscription:
        """Se llama desde la conexión SSE (dentro del event loop)."""
        subscription = Subscription(
            subscriber=subscriber, loop=asyncio.get_running_loop()
        )
        with self._lock:
            self._subscriptions.add(subscription)
        return subscription

    def unsubscribe(self, subscription: Subscription) -> None:
        with self._lock:
            self._subscriptions.discard(subscription)

    @property
    def connections(self) -> int:
        with self._lock:
            return len(self._subscriptions)

    def dispatch(self, event: RealtimeEvent) -> None:
        """Entrega el evento a cada conexión que lo pueda recibir. Se puede llamar
        desde cualquier hilo."""
        with self._lock:
            targets = [
                s for s in self._subscriptions if can_receive(s.subscriber, event)
            ]
        for subscription in targets:
            try:
                subscription.loop.call_soon_threadsafe(subscription.offer, event)
            except RuntimeError:
                # El loop de esa conexión ya se cerró (apagado): se descarta
                self.unsubscribe(subscription)

    def broadcast_resync(self) -> None:
        self.dispatch(RESYNC_EVENT)


# Instancia única del proceso (el oyente escribe aquí; el stream lee de aquí)
broker = EventBroker()
