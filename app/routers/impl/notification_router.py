import asyncio
import os
from typing import Sequence

from fastapi import Request
from fastapi.responses import FileResponse

from app.clients.auth_client import AuthClient
from app.config.bindings import inject
from app.exceptions.authorization_exception import AuthorizationException
from app.exceptions.not_found_exception import NotFoundException
from app.models.notification import Notification
from app.routers.router_wrapper import RouterWrapper
from app.services.notification.notification_service import NotificationService

SNAPSHOTS_DIR = "/var/lib/notifications-manager/data/snapshots"


class NotificationRouter(RouterWrapper):
    @inject
    def __init__(self, notification_service: NotificationService, auth_client: AuthClient):
        super().__init__(prefix=f"/notification")
        self.notification_service = notification_service
        self.auth_client = auth_client

    async def _require_login(self, request: Request, allow_query_token: bool = False):
        token = request.headers.get("Authorization")
        if not token and allow_query_token and request.query_params.get("auth_token"):
            token = f"Bearer {request.query_params['auth_token']}"
        user = await self.auth_client.get_authenticated_user(token) if token else None
        if user is None:
            raise AuthorizationException("Not authorized")

    def _define_routes(self):
        @self.router.get("/", operation_id="get_all_notifications_with_slash")
        @self.router.get("", operation_id="get_all_notifications_without_slash")
        async def get_all_notifications(request: Request, offset: int = 0) -> Sequence[Notification]:
            await self._require_login(request)
            return await asyncio.to_thread(self.notification_service.get_all_paginated, offset=offset)

        @self.router.get("/snapshot/{filename}")
        async def get_snapshot(request: Request, filename: str):
            await self._require_login(request, allow_query_token=True)
            # Sanitize filename
            safe_name = os.path.basename(filename)
            filepath = os.path.join(SNAPSHOTS_DIR, safe_name)
            if not os.path.exists(filepath):
                raise NotFoundException("Snapshot not found")
            return FileResponse(filepath, media_type="image/jpeg")
