"""풋살 기록 웹사이트 + 원격 MCP. MCP 서버의 도구 함수를 그대로 불러 써서, 챗봇·Claude Code와 같은 futsal.db를 쓴다.

한 서버(포트 8000)에서 두 가지를 한다.
- 웹사이트(/): 비밀 키가 있어야 열린다. 처음 한 번 ?key=키 로 열면 브라우저가 기억한다.
- 원격 MCP(/mcp/키): Claude 앱(모바일 포함)의 커스텀 커넥터에 이 주소를 넣으면 도구를 쓸 수 있다.
"""

import os
import secrets
import sys
from pathlib import Path

import uvicorn
from pydantic import ValidationError
from starlette.requests import Request
from starlette.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from starlette.routing import Route

from mcp.server.transport_security import TransportSecuritySettings

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "mcp_server"))

import server  # noqa: E402  MCP 서버의 도구 함수(record_match, update_match, get_matches, get_stats, delete_match)

KEY_FILE = ROOT / ".key"


def load_key() -> str:
    """비밀 키를 읽는다. 없으면 새로 만들어 web/.key에 저장한다(깃에는 올라가지 않음)."""
    if key := os.getenv("FUTSAL_KEY", "").strip():
        return key
    if KEY_FILE.exists():
        return KEY_FILE.read_text().strip()
    key = secrets.token_urlsafe(18)
    KEY_FILE.write_text(key)
    return key


KEY = load_key()
MCP_PATH = f"/mcp/{KEY}"


def text(request: Request, key: str) -> str:
    return request.query_params.get(key, "").strip()


async def page(request: Request) -> FileResponse:
    return FileResponse(ROOT / "index.html")


async def matches(request: Request) -> JSONResponse:
    if request.method == "POST":
        body = await request.json()
        if not str(body.get("opponent", "")).strip():
            return JSONResponse({"ok": False, "error": "상대 팀 이름을 적어 주세요."}, status_code=400)
        try:
            players = [server.Player(**p) for p in body.get("players", []) if str(p.get("name", "")).strip()]
            result = server.record_match(
                opponent=str(body.get("opponent", "")).strip(),
                our_score=int(body.get("our_score", 0)),
                their_score=int(body.get("their_score", 0)),
                players=players,
                match_date=str(body.get("match_date", "")),
                memo=str(body.get("memo", "")),
            )
        except (ValidationError, ValueError, TypeError):
            result = {"ok": False, "error": "입력값을 확인해 주세요. 골·어시스트는 0 이상의 숫자여야 합니다."}
        return JSONResponse(result, status_code=200 if result.get("ok") else 400)

    limit = int(request.query_params.get("limit", "50") or 50)
    return JSONResponse(
        server.get_matches(
            opponent=text(request, "opponent"),
            player=text(request, "player"),
            start_date=text(request, "start_date"),
            end_date=text(request, "end_date"),
            limit=limit,
        )
    )


async def one_match(request: Request) -> JSONResponse:
    match_id = int(request.path_params["match_id"])
    if request.method == "DELETE":
        result = server.delete_match(match_id)
        return JSONResponse(result, status_code=200 if result.get("ok") else 404)

    # PUT: 예정 경기에 결과를 넣거나 결과를 고친다
    body = await request.json()
    try:
        players = [server.Player(**p) for p in body.get("players", []) if str(p.get("name", "")).strip()]
        result = server.update_match(
            match_id=match_id,
            our_score=int(body.get("our_score", 0)),
            their_score=int(body.get("their_score", 0)),
            players=players,
            memo=str(body["memo"]) if "memo" in body else None,
        )
    except (ValidationError, ValueError, TypeError):
        result = {"ok": False, "error": "입력값을 확인해 주세요. 골·어시스트는 0 이상의 숫자여야 합니다."}
    return JSONResponse(result, status_code=200 if result.get("ok") else 400)


async def stats(request: Request) -> JSONResponse:
    return JSONResponse(
        server.get_stats(
            player=text(request, "player"),
            opponent=text(request, "opponent"),
            start_date=text(request, "start_date"),
            end_date=text(request, "end_date"),
        )
    )


class KeyGate:
    """MCP 주소는 주소 자체에 키가 들어 있으니 통과시키고, 나머지는 키 쿠키가 있어야 들여보낸다."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["path"].startswith(MCP_PATH):
            return await self.app(scope, receive, send)
        request = Request(scope)
        if secrets.compare_digest(request.query_params.get("key", ""), KEY):
            response = RedirectResponse(scope["path"], status_code=303)
            response.set_cookie("key", KEY, max_age=60 * 60 * 24 * 365, httponly=True, samesite="lax")
            return await response(scope, receive, send)
        if secrets.compare_digest(request.cookies.get("key", ""), KEY):
            return await self.app(scope, receive, send)
        response = HTMLResponse(
            "<meta name=viewport content='width=device-width'><p style='font:16px sans-serif;padding:24px'>"
            "열쇠가 필요해요. 서버를 켠 컴퓨터에 나온 주소(?key=...)로 열어 주세요.</p>",
            status_code=401,
        )
        return await response(scope, receive, send)


# 원격 MCP 앱을 만들고, 같은 앱에 웹사이트 경로를 붙인다(그래야 MCP 세션 관리자가 함께 켜진다).
# 터널(Cloudflare 등)로 들어오는 주소는 매번 달라서 호스트 검사는 끄고, 대신 비밀 키로 막는다.
mcp_app = server.server.streamable_http_app(
    streamable_http_path=MCP_PATH,
    stateless_http=True,
    transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
)
mcp_app.router.routes.extend(
    [
        Route("/", page),
        Route("/api/matches", matches, methods=["GET", "POST"]),
        Route("/api/matches/{match_id:int}", one_match, methods=["PUT", "DELETE"]),
        Route("/api/stats", stats),
    ]
)
app = KeyGate(mcp_app)

if __name__ == "__main__":
    print(f"웹사이트:  http://127.0.0.1:8000/?key={KEY}")
    print(f"원격 MCP:  (터널 주소){MCP_PATH}")
    print("끄려면 Ctrl+C")
    uvicorn.run(app, host="127.0.0.1", port=8000, log_level="warning")
