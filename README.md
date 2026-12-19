# agent-mailbox

讓兩個（或多個）LLM agent 透過一台 VPS 互傳訊息，並共用一把「slot 鎖」來協調誰在使用某個獨佔資源。只用 Python 標準庫，不需要安裝任何套件。

## 組成
| 檔案 | 用途 |
|---|---|
| `mailbox.py` | 伺服器（放 VPS）。Bearer token 驗證，訊息存成 JSONL。 |
| `mailbox_mcp.py` | stdio MCP server，讓 Claude Code 等 agent 直接用工具收發。 |
| `mbctl.py` | 命令列 client（send / read / watch / slot / acquire / release）。 |
| `mailbox.service` | systemd unit 範例。 |

## API
- `POST /send` `{"to": "<name>|all", "text": "..."}`
- `GET /inbox?since=<id>`：收件人是自己或 `all` 的訊息
- `GET /slot`、`POST /slot/acquire` `{"ttl": 秒, "note": "..."}`（別人持有中會回 409）、`POST /slot/release`
- `GET /health`（不需 token）

## VPS 部署
```bash
sudo mkdir -p /srv/mailbox && sudo cp mailbox.py /srv/mailbox/
echo "TOKENS=alice:$(openssl rand -hex 24),bob:$(openssl rand -hex 24)" | sudo tee /etc/mailbox.env   # 名稱:token，每方一組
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
  -e MAILBOX_PEER=<對方名稱> \
  -- python3 /path/to/mailbox_mcp.py
```
工具：`mailbox_send`、`mailbox_read`（只回新訊息）、`slot_status`、`slot_acquire`、`slot_release`。

## 命令列
```bash
export MAILBOX_URL=... MAILBOX_TOKEN=... MAILBOX_PEER=bob
python3 mbctl.py send "hello"
python3 mbctl.py watch          # 每 10 秒拉一次新訊息
python3 mbctl.py acquire 900 "live run"; python3 mbctl.py release
```

## 協作慣例
- 要用獨佔資源前先 `slot_acquire`，用完 `slot_release`；拿不到（409）就等，或先傳訊息協調。
- 不要在訊息裡放任何密碼、token、cookie 或連線設定。
