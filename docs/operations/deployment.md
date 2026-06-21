# 部署文件（Deployment Guide）

> 本文件涵蓋本地開發與正式環境的部署流程。基礎架構元件與拓樸見
> [infrastructure.md](infrastructure.md)；故障與資料復原見
> [disaster-recovery.md](disaster-recovery.md)。

---

## 1. 部署方式總覽

| 環境 | Compose 檔 | 用途 |
|------|-----------|------|
| 本地開發 | `docker-compose.local.yml` | 開發、測試、CI |
| 正式 | `docker-compose.production.yml` | 線上部署 |
| 文件 | `docker-compose.docs.yml` | Sphinx 文件建置 |

技術堆疊：Python 3.14、Django 6.0.6、DRF 3.17.1、Celery 5.6.3 + Redis 8、PostgreSQL 18。

## 2. 前置需求

- Docker 與 Docker Compose
- （可選）`just` 任務執行器與 `uv` 套件管理器
- 環境變數檔（見 §5）

## 3. 本地部署

```bash
# 1. 啟動完整堆疊（django + postgres + redis + celeryworker + celerybeat + flower + mailpit）
docker compose -f docker-compose.local.yml up

# 2. 套用資料庫遷移（另開終端機）
docker compose -f docker-compose.local.yml run --rm django python manage.py migrate

# 3. 建立超級使用者（供 Admin 與場景管理）
docker compose -f docker-compose.local.yml run --rm django python manage.py createsuperuser
```

或使用 `justfile` 簡化（預設 `COMPOSE_FILE=docker-compose.local.yml`）：

```bash
just up                       # 背景啟動
just manage migrate           # 執行 manage.py 指令
just manage createsuperuser
just logs                     # 追蹤日誌
just down                     # 停止
```

服務埠：

| 服務 | URL |
|------|-----|
| Django | http://localhost:8000 |
| Swagger UI | http://localhost:8000/api/docs/ |
| Flower（Celery 監控） | http://localhost:5555 |
| Mailpit（開發郵件） | http://localhost:8025 |

### 預設場景

P1 流程需要一個 `is_default=True` 的場景。資料遷移
`0002_default_scenario.py` 已建立預設場景；亦可於 Admin
（`/admin/conversations/scenario/`）手動建立或調整。

## 4. 正式部署

```bash
# 1. 建置映像（postgres image 會編譯 SCWS + zhparser 中文全文檢索擴充，首次較久）
docker compose -f docker-compose.production.yml build

# 2. 啟動堆疊
docker compose -f docker-compose.production.yml up -d

# 3. 遷移（首次與每次 schema 變更；migration 0004 會 CREATE EXTENSION zhparser）
docker compose -f docker-compose.production.yml run --rm django python manage.py migrate
```

> **zhparser 中文全文檢索（issue #16）**：對話管理介面的關鍵字搜尋改用 GIN 索引的
> `tsvector`（zhparser `chinese` 設定），需自訂的 postgres image。若改用受託管的
> PostgreSQL（無法自行安裝擴充），需另行評估 `pg_bigm` 或 `simple` config + `pg_trgm`
> 的替代方案。`migrations/0004` 套用時須以具 `CREATE EXTENSION` 權限的角色執行。

正式堆疊服務：`django`（gunicorn）、`postgres`、`redis`、`celeryworker`、
`celerybeat`、`flower`、`traefik`（TLS / 反向代理）、`nginx`（媒體靜態檔）。
入口埠 80 / 443（traefik），5555（flower）。

### 部署檢查清單

- [ ] 所有必填環境變數已設定（§5），且 `DJANGO_SECRET_KEY` 為強隨機值
- [ ] `DJANGO_ALLOWED_HOSTS` 已設定為正式網域
- [ ] `DJANGO_SECURE_SSL_REDIRECT` 等安全旗標啟用（見 `config/settings/production.py`）
- [ ] 資料庫遷移已套用且 `makemigrations --check` 無待生成遷移
- [ ] Celery worker / beat 正常連線 Redis（Flower 可見）
- [ ] Celery **beat 程序運行中**——可觀測性週期任務（`emit_queue_depth` / `check_failure_rate`，
      由遷移 `0006` 自動註冊）需 beat 排程才會觸發失敗率告警（#20）
- [ ] 已建立預設場景
- [ ] 備份排程已啟用（見 [disaster-recovery.md](disaster-recovery.md)）

## 5. 環境變數

環境變數檔位於 `.envs/`（不入版控）：

```
.envs/
├── .local/
│   ├── .django       # DJANGO_*, CELERY_*, REDIS_URL …
│   └── .postgres     # POSTGRES_DB / USER / PASSWORD / HOST / PORT
└── .production/
    ├── .django
    └── .postgres
```

正式環境關鍵變數（節錄）：

| 變數 | 說明 |
|------|------|
| `DJANGO_SECRET_KEY` | Django 密鑰（必填、強隨機） |
| `DJANGO_ALLOWED_HOSTS` | 允許的主機名 |
| `DJANGO_CORS_ALLOWED_ORIGINS` | 允許的前端來源（逗號分隔，供 Next.js SPA 串接 API）；正式環境必須明確列舉，**勿用萬用字元** |
| `DATABASE_URL` / `POSTGRES_*` | PostgreSQL 連線 |
| `REDIS_URL` | Celery broker / result backend |
| `CELERY_BROKER_URL` | 預設取自 `REDIS_URL` |
| `DJANGO_SECURE_SSL_REDIRECT` 等 | 安全標頭 / HTTPS 強制 |
| `DRF_THROTTLE_SUBMIT_BURST` | 提交端點每分鐘突發上限（預設 `10/min`） |
| `DRF_THROTTLE_SUBMIT_SUSTAINED` | 提交端點每小時持續上限（預設 `100/hour`） |
| `DRF_THROTTLE_READ` | 讀取端點額度（預設 `120/min`） |
| `DRF_THROTTLE_*_PREMIUM` | 對應 scope 的 `premium` 分級額度（付費方案擴充點） |
| `AI_PROVIDER` | 回覆來源（#24）：`auto`（預設）/ `ollama` / `simulated` |
| `OLLAMA_BASE_URL` | Ollama HTTP API 位址（容器內存取宿主機用 `http://host.docker.internal:11434`） |
| `OLLAMA_MODEL` | 使用的 Ollama 模型名（預設 `llama3.2`） |
| `OLLAMA_TIMEOUT` | 生成逾時秒數（預設 `12.0`；整條重試鏈仍低於 soft time limit） |
| `OLLAMA_PROBE_TIMEOUT` / `OLLAMA_PROBE_TTL` | `auto` 偵測逾時 / 結果快取秒數（預設 `2.0` / `60.0`） |

> AI 回覆來源（#24）與流量限制皆為選填；未設定時採程式內預設值
> （見 [api-reference.md §6.1](../product/api-reference.md)）。`auto` 偵測不到本機 Ollama 時安全
> 回退模擬回覆，正式環境若無 Ollama 服務維持模擬即可。
> 調整後需重啟 web 程序生效。限流計數存於 Django cache：正式環境為 Redis（`production.py`），
> 多 gunicorn worker 間共用計數、額度準確；本地 / 測試為 per-process LocMemCache。
>
> 正式環境多份 `.env` 合併由 `merge_production_dotenvs_in_dotenv.py` 處理。
> 機密一律以環境變數注入，**嚴禁**硬編碼於程式碼（見 [governance/governance.md](../governance/governance.md)）。

## 6. 資料庫遷移管理

```bash
# 檢查是否有未產生的遷移（CI 會強制此檢查）
docker compose -f docker-compose.local.yml run --rm django python manage.py makemigrations --check

# 產生與套用
just manage makemigrations
just manage migrate
```

`conversations` app 既有遷移：

| 遷移 | 內容 |
|------|------|
| `0001_initial` | Scenario / Conversation / Message 與索引 |
| `0002_default_scenario` | 建立預設場景（資料遷移） |
| `0003_scenario_unique_default` | 單一預設的 partial unique 約束 |
| `0004_message_search_vector_and_more` | `Message.search_vector` + GIN 索引（zhparser，#16） |
| `0005_message_metadata` | `Message.metadata`（記錄路由模型，#17） |
| `0006_observability_beat_schedule` | 自動註冊可觀測性 beat 任務（資料遷移，#20） |

## 7. CI/CD

`.github/workflows/ci.yml` 在 PR 與 push 至 `main` 時執行：

1. **linter** — pre-commit（ruff、django-upgrade 等）
2. **pytest** — 於 `docker-compose.local.yml` 中：
   - `makemigrations --check`（缺遷移即失敗）
   - `migrate`
   - `pytest`（全測試）

> CI 注意事項：任何 pre-commit 自動修正造成的 diff 都會使 CI 失敗；
> 提交前請先在本地跑 `pre-commit run --all-files`。

## 8. 滾動更新與回滾

- **更新**：建置新映像 → 套用遷移（須向後相容）→ 重啟服務。
- **回滾**：切回前一版映像標籤並重啟；若遷移不可逆，依
  [disaster-recovery.md](disaster-recovery.md) 的還原程序處理資料。
- 遷移原則：採**向後相容**（先加欄位、後切流量、再清理），避免破壞性 schema 變更導致回滾困難。
