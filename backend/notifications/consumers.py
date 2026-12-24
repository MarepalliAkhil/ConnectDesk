from urllib.parse import parse_qs

from asgiref.sync import sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer

from .services import redeem_ws_ticket


class NotificationConsumer(AsyncJsonWebsocketConsumer):
    """ws/notifications?ticket=... ; the ticket comes from POST /api/realtime/ticket."""

    joined: list[str] = []

    async def connect(self):
        query = parse_qs(self.scope.get("query_string", b"").decode())
        groups = await sync_to_async(redeem_ws_ticket)((query.get("ticket") or [""])[0])
        if not groups:
            await self.close(code=4401)
            return
        self.joined = groups
        for name in groups:
            await self.channel_layer.group_add(name, self.channel_name)
        await self.accept()

    async def disconnect(self, code):
        for name in self.joined:
            await self.channel_layer.group_discard(name, self.channel_name)

    async def notify(self, event):
        await self.send_json(event["payload"])
