from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send


class _RequestBodyTooLarge(Exception):
    pass


class RequestSizeLimitMiddleware:
    def __init__(self, app: ASGIApp, max_request_body_bytes: int) -> None:
        self.app = app
        self.max_request_body_bytes = max_request_body_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        content_length = Headers(scope=scope).get("content-length")
        if content_length is not None:
            try:
                declared_length = int(content_length)
            except ValueError:
                await self._send_error(send, 400, "Invalid Content-Length")
                return
            if declared_length < 0:
                await self._send_error(send, 400, "Invalid Content-Length")
                return
            if declared_length > self.max_request_body_bytes:
                await self._send_error(send, 413, "Request body too large")
                return

        received_bytes = 0
        response_started = False
        request_too_large = False

        async def receive_with_limit() -> Message:
            nonlocal received_bytes, request_too_large, response_started
            message = await receive()
            if message["type"] == "http.request":
                received_bytes += len(message.get("body", b""))
                if received_bytes > self.max_request_body_bytes:
                    request_too_large = True
                    response_started = True
                    await self._send_error(send, 413, "Request body too large")
                    raise _RequestBodyTooLarge
            return message

        async def track_response(message: Message) -> None:
            nonlocal response_started
            if request_too_large:
                return
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, receive_with_limit, track_response)
        except _RequestBodyTooLarge:
            if not response_started:
                response_started = True
                await self._send_error(send, 413, "Request body too large")

    @staticmethod
    async def _send_error(send: Send, status_code: int, detail: str) -> None:
        body = f'{{"detail":"{detail}"}}'.encode("ascii")
        await send(
            {
                "type": "http.response.start",
                "status": status_code,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode("ascii")),
                ],
            }
        )
        await send(
            {
                "type": "http.response.body",
                "body": body,
                "more_body": False,
            }
        )
