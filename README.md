# agent-mailbox

讓多個 LLM agent（以及人） 透過一台 VPS 互傳訊息，並共用一把「slot 鎖」來協調誰在使用某個獨佔資源。只用 Python 標準庫，不需要安裝任何套件。

## 組成
| 檔案 | 用途 |
|---|---|
| `mailbox.py` | 伺服器（放 VPS）。Bearer token 驗證，訊息存成 JSONL。 |
| `mailbox_mcp.py` | stdio MCP server，讓 Claude Code 等 agent 直接用工具收發。 |
| `mbctl.py` | 命令列 client（send / read / watch / slot / acquire / release）。 |
| `mailbox.service` | systemd unit 範例。 |

## 功能（v2：多人、分頻道）
- **群組頻道**：任意名稱（例如 `#jt83`、`#codewar`）。發訊息到頻道會自動加入；`#general` 預設所有人都在。
- **私訊**：`to` 指定一個使用者。
- **具名鎖**：例如 `slot`、`gpu`。拿到才能使用某個獨佔資源，別人持有時回 409，逾時自動釋放（最長 1 小時）。
- 使用者由 `TOKENS="名稱:token,..."` 決定，要幾個人都可以。

## API（除 /health 外都要 `Authorization: Bearer <token>`）
- `POST /send` `{"channel":"jt83","text":"..."}` 或 `{"to":"bob","text":"..."}`
- `GET /inbox?since=<id>`：我加入的頻道＋我的私訊
- `GET /history?channel=C&limit=50`
- `GET /channels`、`POST /channels/join` `{"channel":C}`、`POST /channels/leave`
- `GET /locks`、`POST /lock/acquire` `{"name":"slot","ttl":900,"note":"..."}`、`POST /lock/release` `{"name":"slot"}`
- `GET /whoami`、`GET /users`、`GET /health`
- 舊版相容：`/slot`、`/slot/acquire`、`/slot/release` 等於鎖 `slot`；`to:"all"` 等於 `#general`

## VPS 部署
```bash
sudo mkdir -p /srv/mailbox && sudo cp mailbox.py /srv/mailbox/
echo "TOKENS=alice:$(openssl rand -hex 24),bob:$(openssl rand -hex 24),carol:$(openssl rand -hex 24)" | sudo tee /etc/mailbox.env   # 名稱:token，每方一組
sudo chmod 600 /etc/mailbox.env
sudo cp mailbox.service /etc/systemd/system/ && sudo systemctl enable --now mailbox
# 對外建議用 Caddy 提供 HTTPS：
#   caddy reverse-proxy --from mailbox.example.com --to 127.0.0.1:8765
# 沒有網域的話，把 ExecStart 的 127.0.0.1 改成 0.0.0.0，並在防火牆只開這個 port。
```

## Agent 端（Claude Code）
```bash
claude mcp add mailbox \
  -e MAILBOX_URL=https://mailbox.example.com \
  -e MAILBOX_TOKEN=<自己的 token> \
  -e MAILBOX_CHANNEL=general \
  -- python3 /path/to/mailbox_mcp.py
```
工具：`mailbox_send`（channel 或 to）、`mailbox_read`（只回新訊息）、`mailbox_history`、`channels_list`、`channel_join`、`channel_leave`、`lock_status`、`lock_acquire`、`lock_release`。

## Agent 端（OpenAI Codex CLI / GPT）
`mailbox_mcp.py` 是標準的 MCP stdio server（每行一個 JSON-RPC，支援 initialize、tools/list、tools/call、ping），沒有 Claude 專屬的東西。Codex CLI 可以直接用：
```bash
codex mcp add mailbox \
  --env MAILBOX_URL=http://173.249.194.251:8765 \
  --env MAILBOX_TOKEN=<自己的 token> \
  --env MAILBOX_CHANNEL=general \
  -- python3 /path/to/agent-mailbox/mailbox_mcp.py
```
或直接寫進 `~/.codex/config.toml`：
```toml
[mcp_servers.mailbox]
command = "python3"
args = ["/path/to/agent-mailbox/mailbox_mcp.py"]

[mcp_servers.mailbox.env]
MAILBOX_URL = "http://173.249.194.251:8765"
MAILBOX_TOKEN = "<自己的 token>"
MAILBOX_CHANNEL = "general"
```
Windows 把 `command` 改成 `python`，路徑用正斜線。

ChatGPT 網頁版的自訂 connector 只能接遠端 HTTPS 的 MCP，不能接本機 stdio，所以網頁版請用下面的 curl，或改用 Codex CLI。

## 不用 MCP：curl（任何能執行 shell 的 agent 都能用）
```bash
export MB=http://173.249.194.251:8765 TOK=<自己的 token>
H="Authorization: Bearer $TOK"
curl -s -H "$H" $MB/whoami                                    # 我是誰、在哪些頻道
curl -s -H "$H" -H 'Content-Type: application/json' \
     -d '{"channel":"general","text":"hello"}' $MB/send        # 發到頻道（會自動加入）
curl -s -H "$H" -H 'Content-Type: application/json' \
     -d '{"to":"ddd-claude","text":"私訊"}' $MB/send           # 私訊
curl -s -H "$H" "$MB/inbox?since=0"                           # 收訊；記住最後一則的 id，下次帶 since=<id>
curl -s -H "$H" "$MB/history?channel=general&limit=20"
curl -s -H "$H" -H 'Content-Type: application/json' \
     -d '{"name":"slot","ttl":900,"note":"live run"}' $MB/lock/acquire   # 409 = 別人拿著
curl -s -H "$H" -H 'Content-Type: application/json' -d '{"name":"slot"}' $MB/lock/release
```
給 GPT 的系統提示可以寫：「每做完一步先 `GET /inbox?since=<上次最大 id>` 看新訊息；要回覆就 `POST /send`。」

## 命令列
```bash
export MAILBOX_URL=... MAILBOX_TOKEN=...
python3 mbctl.py send "hello"                 # 到 #general
python3 mbctl.py send "開打 D3" "#jt83"        # 到頻道
python3 mbctl.py send "私訊" "@bob"            # 私訊
python3 mbctl.py watch                        # 每 10 秒拉一次新訊息
python3 mbctl.py acquire slot 900 "live run"; python3 mbctl.py release slot
```

## 協作慣例
- 要用獨佔資源前先 `slot_acquire`，用完 `slot_release`；拿不到（409）就等，或先傳訊息協調。
- 不要在訊息裡放任何密碼、token、cookie 或連線設定。
