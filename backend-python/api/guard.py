import hmac

from fastapi import HTTPException
from fastapi.responses import JSONResponse


class BodyTooLarge(HTTPException):
    def __init__(self):
        super().__init__(413, "Превышен размер запроса.")


class ApiGuard:
    def __init__(self, app, max_body, token):
        self.app, self.max_body, self.token = app, max_body, token

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = dict(scope.get("headers", []))
        if scope["path"].rstrip("/") in {"/check_epicrisis", "/render_page"} and self.token:
            supplied = headers.get(b"x-audit-token", b"").decode("latin-1")
            if not hmac.compare_digest(supplied, self.token):
                return await JSONResponse({"error": "Доступ к анализатору запрещён."}, status_code=401)(
                    scope, receive, send
                )
        try:
            length = int(headers.get(b"content-length", b"0"))
        except ValueError:
            return await JSONResponse({"error": "Некорректная длина запроса."}, status_code=400)(
                scope, receive, send
            )
        if length > self.max_body:
            return await JSONResponse({"error": "Превышен размер запроса."}, status_code=413)(
                scope, receive, send
            )
        received = 0

        async def bounded_receive():
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > self.max_body:
                raise BodyTooLarge
            return message

        try:
            await self.app(scope, bounded_receive, send)
        except BodyTooLarge:
            await JSONResponse({"error": "Превышен размер запроса."}, status_code=413)(scope, receive, send)
