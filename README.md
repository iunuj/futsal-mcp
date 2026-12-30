# 풋살 기록 MCP

우리 팀 풋살 경기 결과와 선수별 골·어시스트를 저장하고, 조회·통계·삭제를 해 주는 MCP입니다.
[my-mcp-lab](https://github.com/pekopekopekopayo/my-mcp-lab)의 구조를 참고했습니다.

| 폴더 | 하는 일 |
|---|---|
| `mcp_server/` | **도구를 가진 쪽.** 경기 기록을 `futsal.db`(SQLite)에 저장하는 도구 다섯 개 |
| `mcp_client/` | **도구를 쓰는 쪽.** 서버에 연결해서 AI가 도구를 쓰게 하는 챗봇 |

```
나 → mcp_client/chat.py ⇄ AI (어떤 도구를 쓸지 고름)
            ⇅ MCP
     mcp_server/server.py (도구를 실행함) → futsal.db
```

## 도구

| 도구 | 하는 일 |
|---|---|
| `record_match` | 경기 결과 기록: 날짜, 상대 팀, 스코어, 뛴 선수와 선수별 골·어시스트, 메모. 오늘 이후 날짜면 **경기 예정**으로 저장 |
| `update_match` | 예정 경기에 결과를 넣거나 결과를 고침 |
| `get_matches` | 경기 결과 조회: 상대 팀, 선수, 기간으로 걸러서 최신순으로 |
| `get_stats` | 승률·득점·어시스트 계산: 팀 전적(승/무/패, 승률, 득점, 실점)과 선수별 순위, 또는 한 선수의 개인 기록 |
| `delete_match` | 경기 기록 삭제: 경기 번호(`match_id`)로 지우고 선수 기록도 함께 지움 |

승률은 `승 / 전체 경기 × 100`이고 무승부도 전체 경기에 들어갑니다. 결과가 없는 예정 경기는 통계에서 빠집니다. 선수 골 합계가 팀 점수보다 많으면 저장하지 않습니다.

## 설치

파이썬 3.10 이상이 필요합니다.

macOS

```bash
cd my_mcp
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

Windows (PowerShell)

```powershell
cd my_mcp
py -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
```

## 실행

### 1. 내 챗봇에서 쓰기

```bash
.venv/bin/python mcp_client/chat.py
```

```powershell
.venv\Scripts\python mcp_client\chat.py
```

AI 키를 붙여넣고(화면에 안 보이고 저장하지 않음) 말해 봅니다. 키는 `AI_API_KEY` 환경 변수로 줄 수도 있고,
`AI_BASE_URL`, `AI_MODEL`로 OpenAI 호환 API 주소와 모델을 바꿀 수 있습니다.

- "오늘 FC번개랑 해서 5:3으로 이겼어. 준이 3골 1어시, 민수 2골 2어시, 지호도 뛰었어. 기록해 줘"
- "최근 경기 보여 줘"
- "우리 팀 승률이랑 득점 순위 알려 줘"
- "준 개인 기록은?"
- "FC번개전 기록 지워 줘"

### 2. Claude Code에서 쓰기

```bash
claude mcp add --scope user futsal-record -- "$PWD/.venv/bin/python" "$PWD/mcp_server/server.py"
```

```powershell
claude mcp add --scope user futsal-record -- "$PWD\.venv\Scripts\python.exe" "$PWD\mcp_server\server.py"
```

Claude Code를 껐다 켜고 `/mcp`에서 `futsal-record`를 확인한 뒤 위와 같이 물어봅니다.
챗봇과 Claude Code가 같은 `futsal.db`를 쓰므로, 한쪽에서 기록한 경기를 다른 쪽에서도 볼 수 있습니다.

### 3. 웹사이트에서 보기

```bash
.venv/bin/python web/app.py
```

```powershell
.venv\Scripts\python web\app.py
```

브라우저에서 http://127.0.0.1:8000 을 엽니다. 팀 전적, 선수 순위, 경기 목록, 일정 달력을 보고 경기를 기록·삭제할 수 있습니다.
`web/app.py`는 MCP 서버의 도구 함수를 그대로 불러 쓰므로 규칙(골 합계 검사 등)과 `futsal.db`가 챗봇·Claude Code와 같습니다.

처음 켜면 비밀 키를 만들어 `web/.key`에 저장하고(깃에는 안 올라감), 키가 붙은 주소를 출력합니다.
키 없이 열면 401이 나옵니다.

### 4. 휴대폰(Claude 모바일 앱)에서 쓰기

서버는 이 컴퓨터에 두고 터널로 밖에서 들어오게 합니다. `web/app.py`가 웹사이트와 원격 MCP(`/mcp/키`)를 같이 엽니다.

```bash
brew install cloudflared                       # 처음 한 번
.venv/bin/python web/app.py                    # 터미널 1
cloudflared tunnel --url http://127.0.0.1:8000 # 터미널 2: https://xxxx.trycloudflare.com 주소가 나옴
```

- **웹사이트**: 휴대폰 브라우저로 `https://xxxx.trycloudflare.com/?key=키` 를 한 번 열면 그다음부터는 키 없이 열립니다.
- **Claude 앱**: claude.ai → 설정 → 커넥터 → 커스텀 커넥터 추가에 `https://xxxx.trycloudflare.com/mcp/키` 를 넣습니다.
  모바일 앱에서도 같은 커넥터가 보이고, "오늘 경기 기록해 줘"처럼 말하면 됩니다.
- 컴퓨터가 꺼지거나 잠자기에 들어가면 안 됩니다(`caffeinate -i`로 잠자기를 막을 수 있음).
- 임시 터널은 다시 켤 때마다 주소가 바뀝니다. 그때는 커넥터 주소를 새 주소로 고칩니다. 새 주소는 1~2분 뒤부터 열립니다.
- 키가 새면 `web/.key`를 지우고 서버를 다시 켜면 새 키가 만들어집니다.

### 서버만 확인하기

```bash
.venv/bin/python mcp_server/server.py
```

아무것도 출력하지 않고 기다리면 정상입니다(stdio로 MCP 클라이언트를 기다림). `Ctrl+C`로 끕니다.

## 막혔을 때

- **도구가 안 보임**: 서버 코드를 고친 뒤에는 Claude Code나 챗봇을 껐다 켭니다.
- **서버 연결 실패**: 서버 코드에 `print()`가 있으면 끊깁니다. `.venv` 안의 파이썬으로 연결했는지도 봅니다.
- **`mcp.server.fastmcp` 없음 오류**: 여기서는 mcp 2.x의 `from mcp.server.mcpserver import MCPServer`를 씁니다.
- **기록 초기화**: `mcp_server/futsal.db` 파일을 지우면 빈 상태로 다시 시작합니다.
- **연결 끊기**: `claude mcp remove --scope user futsal-record`
