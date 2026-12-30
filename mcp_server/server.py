"""풋살 기록 MCP 서버. 우리 팀 경기 결과와 선수별 골·어시스트를 저장하고, 조회·통계·삭제를 해 준다."""

import sqlite3
from datetime import date
from pathlib import Path

from pydantic import BaseModel, Field

from mcp.server.mcpserver import MCPServer

FOLDER = Path(__file__).resolve().parent
DB = FOLDER / "futsal.db"

server = MCPServer("futsal-record")


class Player(BaseModel):
    """경기에 뛴 우리 팀 선수 한 명의 기록."""

    name: str = Field(description="선수 이름")
    goals: int = Field(default=0, ge=0, description="이 경기에서 넣은 골 수")
    assists: int = Field(default=0, ge=0, description="이 경기에서 한 어시스트 수")


def connect() -> sqlite3.Connection:
    """기록 파일을 연다. 처음이면 표를 만든다."""
    conn = sqlite3.connect(DB)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute(
        """CREATE TABLE IF NOT EXISTS matches (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            date TEXT NOT NULL,
            opponent TEXT NOT NULL,
            our_score INTEGER NOT NULL,
            their_score INTEGER NOT NULL,
            memo TEXT NOT NULL DEFAULT ''
        )"""
    )
    if "scheduled" not in [row[1] for row in conn.execute("PRAGMA table_info(matches)")]:
        # 1이면 아직 결과가 없는 예정 경기. 통계에서는 빠진다.
        conn.execute("ALTER TABLE matches ADD COLUMN scheduled INTEGER NOT NULL DEFAULT 0")
    conn.execute(
        """CREATE TABLE IF NOT EXISTS players (
            match_id INTEGER NOT NULL REFERENCES matches(id) ON DELETE CASCADE,
            name TEXT NOT NULL,
            goals INTEGER NOT NULL DEFAULT 0,
            assists INTEGER NOT NULL DEFAULT 0
        )"""
    )
    return conn


def result_of(our: int, their: int) -> str:
    return "승" if our > their else "패" if our < their else "무"


def status_of(day: str, scheduled: int) -> str:
    """경기 상태: 종료(결과 있음), 예정(미래 경기), 결과 대기(날짜는 지났는데 결과를 안 넣음)."""
    if not scheduled:
        return "종료"
    return "예정" if day > date.today().isoformat() else "결과 대기"


def check_result(our_score: int, their_score: int, players: list["Player"]) -> str:
    """점수와 선수 골이 맞는지 본다. 문제가 있으면 오류 문장을, 없으면 빈 문자열을 돌려준다."""
    if our_score < 0 or their_score < 0:
        return "점수는 0 이상이어야 합니다."
    total_goals = sum(p.goals for p in players)
    if total_goals > our_score:
        return f"선수 골 합계({total_goals})가 우리 팀 점수({our_score})보다 많습니다."
    return ""


def where_clause(opponent: str, player: str, start_date: str, end_date: str) -> tuple[str, list]:
    """조회·통계에 같이 쓰는 조건을 만든다."""
    parts, args = [], []
    if opponent:
        parts.append("m.opponent LIKE ?")
        args.append(f"%{opponent}%")
    if player:
        parts.append("m.id IN (SELECT match_id FROM players WHERE name = ?)")
        args.append(player)
    if start_date:
        parts.append("m.date >= ?")
        args.append(start_date)
    if end_date:
        parts.append("m.date <= ?")
        args.append(end_date)
    return (" WHERE " + " AND ".join(parts)) if parts else "", args


@server.tool()
def record_match(
    opponent: str,
    our_score: int = 0,
    their_score: int = 0,
    players: list[Player] | None = None,
    match_date: str = "",
    memo: str = "",
) -> dict:
    """풋살 경기 결과나 앞으로 할 경기 일정을 저장한다. 경기 결과를 알려 주거나 다음 경기 일정을 잡으면 쓴다.

    opponent: 상대 팀 이름. our_score/their_score: 우리 팀/상대 팀 점수.
    players: 경기에 뛴 우리 팀 선수 목록. 골이나 어시스트가 없어도 뛰었으면 넣는다.
    match_date: 경기 날짜 YYYY-MM-DD. 모르면 비워 두면 오늘 날짜로 저장한다.
    match_date가 오늘보다 미래면 '경기 예정'으로 저장한다: 점수는 무시하고, players는 참가 예정 선수로 넣는다.
    예정 경기는 경기가 끝난 뒤 update_match로 결과를 넣는다.
    선수들의 골 합계가 우리 팀 점수보다 많으면 저장하지 않으므로, 먼저 사용자에게 확인한다.
    """
    players = players or []
    day = match_date or date.today().isoformat()
    try:
        date.fromisoformat(day)
    except ValueError:
        return {"ok": False, "error": "날짜는 YYYY-MM-DD 형식이어야 합니다."}
    scheduled = day > date.today().isoformat()
    if scheduled:
        our_score = their_score = 0
        players = [Player(name=p.name) for p in players]
    elif error := check_result(our_score, their_score, players):
        return {"ok": False, "error": error}

    conn = connect()
    with conn:
        cur = conn.execute(
            "INSERT INTO matches (date, opponent, our_score, their_score, memo, scheduled) VALUES (?, ?, ?, ?, ?, ?)",
            (day, opponent.strip(), our_score, their_score, memo, int(scheduled)),
        )
        match_id = cur.lastrowid
        conn.executemany(
            "INSERT INTO players (match_id, name, goals, assists) VALUES (?, ?, ?, ?)",
            [(match_id, p.name.strip(), p.goals, p.assists) for p in players],
        )
    conn.close()
    if scheduled:
        return {"ok": True, "match_id": match_id, "status": "예정", "summary": f"{day} vs {opponent} 경기 예정"}
    return {
        "ok": True,
        "match_id": match_id,
        "status": "종료",
        "summary": f"{day} vs {opponent} {our_score}:{their_score} ({result_of(our_score, their_score)})",
    }


@server.tool()
def update_match(match_id: int, our_score: int, their_score: int, players: list[Player], memo: str | None = None) -> dict:
    """이미 저장된 경기의 결과를 넣거나 고친다. 예정 경기가 끝나서 결과를 알려 주면 쓴다.

    match_id를 모르면 먼저 get_matches로 찾는다. players는 뛴 선수 전체 목록으로, 원래 목록을 바꾼다.
    memo를 주면 메모도 바꾼다. 경기 날짜가 아직 오지 않았으면 결과를 넣을 수 없다.
    """
    if error := check_result(our_score, their_score, players):
        return {"ok": False, "error": error}
    conn = connect()
    row = conn.execute("SELECT date, opponent FROM matches WHERE id = ?", (match_id,)).fetchone()
    if not row:
        conn.close()
        return {"ok": False, "error": f"{match_id}번 경기가 없습니다."}
    day, opp = row
    if day > date.today().isoformat():
        conn.close()
        return {"ok": False, "error": f"{day} 경기는 아직 날짜가 오지 않아서 결과를 넣을 수 없습니다."}
    with conn:
        conn.execute(
            "UPDATE matches SET our_score = ?, their_score = ?, scheduled = 0, memo = COALESCE(?, memo) WHERE id = ?",
            (our_score, their_score, memo, match_id),
        )
        conn.execute("DELETE FROM players WHERE match_id = ?", (match_id,))
        conn.executemany(
            "INSERT INTO players (match_id, name, goals, assists) VALUES (?, ?, ?, ?)",
            [(match_id, p.name.strip(), p.goals, p.assists) for p in players],
        )
    conn.close()
    return {
        "ok": True,
        "match_id": match_id,
        "summary": f"{day} vs {opp} {our_score}:{their_score} ({result_of(our_score, their_score)})",
    }


@server.tool()
def get_matches(
    opponent: str = "",
    player: str = "",
    start_date: str = "",
    end_date: str = "",
    limit: int = 20,
) -> list[dict]:
    """저장된 풋살 경기를 최신순(날짜가 늦은 것부터)으로 찾는다. 지난 경기, 다음 경기 일정, 특정 상대와의 경기, 경기 번호를 물으면 쓴다.

    조건은 모두 선택이다. opponent: 상대 팀 이름 일부. player: 이 선수가 뛴(뛸) 경기만.
    start_date/end_date: YYYY-MM-DD 기간. 결과마다 match_id, status, 승/무/패, 선수별 골·어시스트가 있다.
    status는 종료(결과 있음), 예정(미래 경기), 결과 대기(날짜는 지났는데 결과가 없음) 중 하나다.
    예정·결과 대기 경기는 score가 비어 있고 result가 status와 같다.
    """
    where, args = where_clause(opponent, player, start_date, end_date)
    conn = connect()
    rows = conn.execute(
        f"SELECT m.id, m.date, m.opponent, m.our_score, m.their_score, m.memo, m.scheduled FROM matches m{where} "
        "ORDER BY m.date DESC, m.id DESC LIMIT ?",
        [*args, max(1, limit)],
    ).fetchall()
    found = []
    for match_id, day, opp, our, their, memo, scheduled in rows:
        players = conn.execute(
            "SELECT name, goals, assists FROM players WHERE match_id = ? ORDER BY goals DESC, assists DESC",
            (match_id,),
        ).fetchall()
        status = status_of(day, scheduled)
        found.append(
            {
                "match_id": match_id,
                "date": day,
                "opponent": opp,
                "status": status,
                "score": "" if scheduled else f"{our}:{their}",
                "result": status if scheduled else result_of(our, their),
                "players": [{"name": n, "goals": g, "assists": a} for n, g, a in players],
                "memo": memo,
            }
        )
    conn.close()
    return found


@server.tool()
def get_stats(player: str = "", opponent: str = "", start_date: str = "", end_date: str = "") -> dict:
    """저장된 경기로 승률, 득점, 어시스트를 계산한다. 승률·전적·득점왕·어시스트 순위·개인 기록을 물으면 쓴다.

    player를 주면 그 선수의 출전 수, 골, 어시스트, 출전 경기 승률을 계산한다.
    player를 비우면 팀 전적(승/무/패, 승률, 득점, 실점)과 선수별 순위를 계산한다.
    opponent, start_date/end_date(YYYY-MM-DD)로 상대 팀이나 기간을 좁힐 수 있다.
    승률은 (승 / 전체 경기) × 100 이며, 무승부는 전체 경기에 포함한다. 결과가 없는 예정 경기는 빼고 계산한다.
    """
    where, args = where_clause(opponent, player, start_date, end_date)
    where += (" AND" if where else " WHERE") + " m.scheduled = 0"
    conn = connect()
    matches = conn.execute(f"SELECT m.id, m.our_score, m.their_score FROM matches m{where}", args).fetchall()
    ids = [row[0] for row in matches]
    wins = sum(1 for _, o, t in matches if o > t)
    draws = sum(1 for _, o, t in matches if o == t)
    losses = len(matches) - wins - draws
    record = {
        "games": len(matches),
        "wins": wins,
        "draws": draws,
        "losses": losses,
        "win_rate": round(wins / len(matches) * 100, 1) if matches else 0.0,
    }

    marks = ",".join("?" * len(ids))
    player_rows = (
        conn.execute(
            f"SELECT name, COUNT(*), SUM(goals), SUM(assists) FROM players WHERE match_id IN ({marks}) "
            "GROUP BY name ORDER BY SUM(goals) DESC, SUM(assists) DESC",
            ids,
        ).fetchall()
        if ids
        else []
    )
    conn.close()

    if player:
        mine = next((r for r in player_rows if r[0] == player), None)
        if not mine:
            return {"player": player, "message": "조건에 맞는 출전 기록이 없습니다."}
        _, games, goals, assists = mine
        return {
            "player": player,
            **record,
            "goals": goals,
            "assists": assists,
            "attack_points": goals + assists,
            "goals_per_game": round(goals / games, 2),
        }

    return {
        "team": {
            **record,
            "goals_for": sum(o for _, o, _ in matches),
            "goals_against": sum(t for _, _, t in matches),
        },
        "players": [
            {"name": n, "games": g, "goals": gl, "assists": a, "attack_points": gl + a}
            for n, g, gl, a in player_rows
        ],
    }


@server.tool()
def delete_match(match_id: int) -> dict:
    """경기 기록 하나를 match_id로 지운다. 선수별 골·어시스트도 함께 지워진다.

    match_id를 모르면 먼저 get_matches로 찾고, 지울 경기를 사용자에게 보여 준 뒤 확인을 받고 쓴다.
    """
    conn = connect()
    row = conn.execute(
        "SELECT date, opponent, our_score, their_score, scheduled FROM matches WHERE id = ?", (match_id,)
    ).fetchone()
    if not row:
        conn.close()
        return {"ok": False, "error": f"{match_id}번 경기가 없습니다."}
    with conn:
        conn.execute("DELETE FROM matches WHERE id = ?", (match_id,))
    conn.close()
    day, opp, our, their, scheduled = row
    return {"ok": True, "deleted": f"{match_id}번: {day} vs {opp} " + ("경기 예정" if scheduled else f"{our}:{their}")}


if __name__ == "__main__":
    server.run()
