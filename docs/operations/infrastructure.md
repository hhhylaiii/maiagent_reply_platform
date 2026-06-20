# 基礎設施建構文件（Infrastructure Architecture）

> 本文件描述系統的執行時元件、拓樸、資料流與設定來源。部署步驟見
> [deployment.md](deployment.md)。

---

## 1. 元件拓樸

```
   Browser ──▶ Next.js SPA (frontend/, #25；獨立部署)
                  │ HTTPS + CORS (Authorization: Token …)
                  ▼
                         ┌──────────────┐
   Client ──HTTPS──▶     │   Traefik    │  (TLS 終止、反向代理；正式環境)
                         └──────┬───────┘
                                │
                  ┌─────────────┴──────────────┐
                  │                            │
            ┌─────▼─────┐                ┌─────▼─────┐
            │  Django   │                │   Nginx   │ (靜態 / 媒體檔)
            │ (gunicorn)│                └───────────┘
            │  DRF API  │
            └──┬─────┬──┘
               │     │ 派工 (task.delay, on_commit)
        讀寫    │     ▼
       ┌───────▼──┐  ┌──────────────┐      ┌──────────────────┐
       │ Postgres │  │    Redis     │◀────▶│  Celery worker   │
       │   18     │  │ broker/result│      │ generate_ai_reply│
       └──────────┘  └──────────────┘      └────────┬─────────┘
                            ▲                        │ 回寫
                            │                        ▼
                     ┌──────┴──────┐          ┌──────────────┐
                     │ Celery beat │          │  Postgres    │
                     │ (排程)       │          └──────────────┘
                     └─────────────┘
                     ┌─────────────┐
                     │   Flower    │ (Celery 監控 UI, :5555)
                     └─────────────┘
```

## 2. 元件清單

| 元件 | 技術 | 角色 |
|------|------|------|
| 前端 SPA | Next.js 16 + TypeScript（#25；獨立建置 / 部署） | 終端使用者對話介面；token 認證跨來源呼叫 DRF API（見 [架構 §10](../completion/architecture.md)、[frontend/README.md](../../frontend/README.md)） |
| Web | Django 6.0.6 + DRF 3.17.1（gunicorn） | HTTP API、驗證、派工 |
| 非同步任務 | Celery 5.6.3 worker | 模擬 AI 生成、回寫對話 |
| 排程 | Celery beat（DatabaseScheduler） | 週期任務（django-celery-beat） |
| Broker / Result | Redis 8 | 任務佇列與結果後端 |
| 資料庫 | PostgreSQL 18（psycopg 3）＋ zhparser 中文全文檢索擴充 | 應用資料、對話全文檢索（issue #16） |
| 反向代理 / TLS | Traefik（正式） | 入口、ACME 憑證 |
| 靜態 / 媒體 | Nginx（正式） | 媒體檔服務 |
| 監控 | Flower（:5555） | Celery 任務 / worker 可見性 |
| 開發郵件 | Mailpit（本地，:8025） | 攔截開發郵件 |

## 3. 資料流（提交 → 生成 → 取回）

1. **提交**：`POST /api/conversations/` → 序列化驗證 → 解析場景（slug 或預設）→
   於單一交易內建立 `Conversation(pending)` 與 `Message(user)` → 以
   `transaction.on_commit` 派工，確保 worker 不會在資料列可見前先取走任務。
2. **生成**（worker）：`generate_ai_reply` 將狀態轉 `processing` → `get_provider(scenario)`
   → 模擬生成 → 附加 `Message(assistant)` → 狀態轉 `completed`；失敗則有界重試（3 次）後轉 `failed`。
3. **取回**：`GET /api/conversations/{id}/` 讀取狀態 + 訊息（client 輪詢）。

詳細模組互動序列圖見
[`specs/001-ai-auto-reply/quickstart.md`](../../specs/001-ai-auto-reply/quickstart.md)。

## 4. 設定分層（Settings）

沿用 cookiecutter-django 的分層設定（`config/settings/`）：

| 檔案 | 用途 |
|------|------|
| `base.py` | 共用：apps、DRF、Celery、Spectacular、REST_FRAMEWORK |
| `local.py` | 本地開發覆寫 |
| `production.py` | 正式：安全標頭、HTTPS、儲存後端 |
| `test.py` | 測試：`CELERY_TASK_ALWAYS_EAGER=True`（同步執行任務） |

關鍵設定（`base.py`）：

- `REST_FRAMEWORK`：Session + Token 認證、預設 `IsAuthenticated`、PageNumberPagination（每頁 20）。
- **CORS（django-cors-headers，#25）**：`CORS_URLS_REGEX=^/api/.*$`、`CORS_ALLOWED_ORIGINS`
  取自 `DJANGO_CORS_ALLOWED_ORIGINS`（逗號分隔、明確列舉、正式環境勿用萬用字元；`local.py` 預設
  允許 `http://localhost:3000`）、`CORS_ALLOW_CREDENTIALS=False`（前端以 token 標頭認證、不用 cookie）。
- `CONVERSATION_THROTTLES`：每使用者限流額度，依 scope（提交 burst / 提交 sustained / 讀取）
  再依 tier（`default` / `premium`）分層，每個值皆可由 `DRF_THROTTLE_*` 環境變數覆寫。
  限流類別實作於 `conversations/api/throttling.py`，依使用者 tier 於每次請求動態解析速率。
- `CELERY_BROKER_URL` / `CELERY_RESULT_BACKEND` 取自 `REDIS_URL`；`CELERY_TASK_TIME_LIMIT=300s`、
  `CELERY_TASK_SOFT_TIME_LIMIT=60s`。
- `SPECTACULAR_SETTINGS`：API 標題 / 版本，schema 服務限 `IsAdminUser`。

## 5. 路由註冊

`config/api_router.py` 以 DRF Router 註冊 ViewSet；`config/urls.py` 掛載 `/api/`、
auth-token、OpenAPI schema 與 Swagger UI。新功能 app 對齊既有 `users` app 的慣例接線。

## 6. 持久化與 Volume

| Volume | 掛載點 | 內容 |
|--------|--------|------|
| `*_postgres_data` | `/var/lib/postgresql` | PG 資料（**注意**：PG18+ 須掛 `/var/lib/postgresql`，非 `/data`） |
| `*_postgres_data_backups` | `/backups` | 備份 |
| `*_redis_data` | `/data` | Redis 持久化 |
| `*_django_media` | `/app/.../media` | 上傳媒體 |
| `*_traefik` | `/etc/traefik/acme` | ACME 憑證 |

> 開發容器的 virtualenv 置於 `/venv`（Dockerfile 設定），位於 bind mount 之外，
> 避免 stale anonymous volume 造成 psycopg 啟動問題。

> **自訂 PostgreSQL image（issue #16）**：`compose/production/postgres/Dockerfile` 在
> `postgres:18` 上編譯安裝 SCWS 1.2.3 + zhparser v2.3，提供中文斷詞全文檢索。本地與
> 正式皆使用此 image；build 時間因編譯而較長（build 階段安裝的 build deps 會於同層
> purge 以保持 runtime image 精簡）。`migrations/0004` 以 `CREATE EXTENSION zhparser`
> 啟用，並建立 `chinese` text search configuration。
>
> **斷詞 recall 設定**：`zhparser.multi_short/multi_duality/multi_zall` GUC 以 libpq
> 連線參數設定（`settings.DATABASES["default"]["OPTIONS"]["options"]`），讓索引（trigger）
> 與查詢用同一套斷詞、且不受連線時序影響。若改變 DB 存取路徑（如直連、其他 client），
> 須確保這些 GUC 同樣生效，否則索引與查詢斷詞不一致會導致命中率異常。

## 7. 擴展性（Scalability）

- **水平擴展 worker**：Celery worker 為無狀態，可依負載增加副本數。
- **Web 層**：gunicorn 多 worker；Traefik 可作負載平衡入口。
- **資料庫**：索引已對齊查詢模式；如需更高讀取量可加讀取副本。
- **AI provider 抽象縫**：`get_provider(scenario)` 依 `config.routing` 在 provider registry 上做
  `default`/`weighted`/`fallback` 路由（#17 已交付）；接真實模型只需在 registry 註冊 name→class，
  不需改動呼叫端。

## 8. 可觀測性現況與缺口

- **現況**：Flower 提供 Celery 任務 / worker 可見性；Django 日誌（`CELERY_WORKER_HIJACK_ROOT_LOGGER=False`）。
- **缺口**：結構化日誌、任務指標、追蹤（tracing）尚未導入 —
  追蹤於 [GitHub #—（OPT-004 Observability）](../governance/backlog.md) 與
  [事故處理文件](incident-response.md) 的「待補監控」章節。
