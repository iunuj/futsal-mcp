"""풋살 기록 웹사이트. MCP 서버의 도구 함수를 그대로 불러 써서, 챗봇·Claude Code와 같은 futsal.db를 보여 준다."""

import sys
from pathlib import Path

import uvicorn
from pydantic import ValidationError
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse
from starlette.routing import Route

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "mcp_server"))

import server  # noqa: E402  MCP 서버의 도구 함수(record_match, get_matches, get_stats, delete_match)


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


async def delete(request: Request) -> JSONResponse:
    result = server.delete_match(int(request.path_params["match_id"]))
    return JSONResponse(result, status_code=200 if result.get("ok") else 404)


async def stats(request: Request) -> JSONResponse:
    return JSONResponse(
        server.get_stats(
            player=text(request, "player"),
            opponent=text(request, "opponent"),
            start_date=text(request, "start_date"),
            end_date=text(request, "end_date"),
        )
    )


app = Starlette(
    routes=[
        Route("/", page),
        Route("/api/matches", matches, methods=["GET", "POST"]),
        Route("/api/matches/{match_id:int}", delete, methods=["DELETE"]),
        Route("/api/stats", stats),
    ]
)

if __name__ == "__main__":
    print("풋살 기록 웹사이트: http://127.0.0.1:8000  (끄려면 Ctrl+C)")
    uvicorn.run(app, host="127.0.0.1", port=8000, log_level="warning")
