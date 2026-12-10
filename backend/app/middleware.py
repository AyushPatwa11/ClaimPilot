from tempfile import SpooledTemporaryFile

from starlette.responses import PlainTextResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

MULTIPART_OVERHEAD_BYTES = 64 * 1024
REQUEST_BUFFER_MEMORY_BYTES = 64 * 1024
REQUEST_REPLAY_CHUNK_BYTES = 64 * 1024


class UploadRequestBodyLimitMiddleware:
    def __init__(self, app: ASGIApp, max_body_bytes: int) -> None:
        self.app = app
        self.max_body_bytes = max_body_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] != "http"
            or scope["method"] != "POST"
            or not scope["path"].startswith("/api/cases/")
            or not scope["path"].endswith("/documents")
        ):
            await self.app(scope, receive, send)
            return

        content_lengths = [
            value for name, value in scope.get("headers", []) if name.lower() == b"content-length"
        ]
        if content_lengths:
            if len(content_lengths) != 1 or not content_lengths[0].isdigit():
                await PlainTextResponse("Invalid Content-Length.", status_code=400)(scope, receive, send)
                return
            if int(content_lengths[0]) > self.max_body_bytes:
                await PlainTextResponse("Request body exceeds the allowed size.", status_code=413)(
                    scope, receive, send
                )
                return

        body = SpooledTemporaryFile(max_size=REQUEST_BUFFER_MEMORY_BYTES, mode="w+b")
        body_size = 0
        try:
            while True:
                message = await receive()
                if message["type"] == "http.disconnect":
                    return
                if message["type"] != "http.request":
                    continue

                chunk = message.get("body", b"")
                body_size += len(chunk)
                if body_size > self.max_body_bytes:
                    await PlainTextResponse("Request body exceeds the allowed size.", status_code=413)(
                        scope, receive, send
                    )
                    return
                body.write(chunk)
                if not message.get("more_body", False):
                    break

            body.seek(0)
            replayed = 0

            async def replay_receive() -> Message:
                nonlocal replayed
                if replayed >= body_size:
                    return {"type": "http.request", "body": b"", "more_body": False}
                chunk = body.read(REQUEST_REPLAY_CHUNK_BYTES)
                replayed += len(chunk)
                return {
                    "type": "http.request",
                    "body": chunk,
                    "more_body": replayed < body_size,
                }

            await self.app(scope, replay_receive, send)
        finally:
            body.close()
