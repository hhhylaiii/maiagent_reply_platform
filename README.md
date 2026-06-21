# MaiAgent Reply Platform

> Gen AI auto-reply platform backend for customer service and knowledge management.

[![Built with Cookiecutter Django](https://img.shields.io/badge/built%20with-Cookiecutter%20Django-ff69b4.svg?logo=cookiecutter)](https://github.com/cookiecutter/cookiecutter-django/)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)

License: MIT

---

## 專案簡介

MaiAgent Reply Platform 是一個**生成式 AI 自動回覆**後端系統。使用者在某個**場景
（Scenario）**下送出查詢，系統即時記錄並回傳 `pending`（不阻塞），由背景 Celery 任務
呼叫 AI 模型（可切換本機 Ollama 真實 LLM 或內建模擬回覆，#24）生成回覆並回寫對話，
使用者再以**輪詢**取回結果。業務人員透過 Django Admin 稽核對話與管理場景設定。

核心流程：

```
使用者 ──POST 查詢──▶ API（即時落地, status=pending）──派工──▶ Celery worker
                                                                  │ AI 生成（Ollama / 模擬）
使用者 ◀──輪詢取回（status=completed + 回覆）──── API ◀──回寫──────┘
```

對話狀態機：`pending → processing → completed`，失敗則 `pending/processing → failed`
（可重試錯誤指數退避重試 3 次後，或不可重試錯誤快速失敗）。

### 主要特性

- **非同步回覆**：提交不阻塞（SC-001 < 1 秒），回覆由 Celery 背景生成；可重試失敗以全抖動
  指數退避重試、不可重試錯誤快速失敗，終態落 `failed`（FR-008 / #18）。
- **彈性資料模型**：`Scenario` + `Conversation` + `Message`（附加式，支援多輪對話）。
- **安全設計**：全端點需認證、對話依擁有權過濾、UUID 主鍵防枚舉、內部錯誤不外露。
- **流量限制**：提交端點每使用者雙層限流（每分鐘突發 + 每小時持續，保護外部 AI 成本），
  讀取端點獨立額度；額度可由環境變數調整並支援付費分級（FR-017）。
- **場景風格化**：每個場景以 `config.system_prompt` 設定角色（persona）驅動回覆風格——Ollama 來源時
  帶入 `/api/generate` 的 `system` 欄位，模擬來源時可用 `config.simulated_reply` 回傳固定答覆。內建三個
  場景：`default`（親切助理）/ `customer-support`（專業客服）/ `technical`（技術精簡），由遷移
  `0007_scenario_style_personas` 種入。
- **多模型路由**：場景 `config.routing` 依 `default` / `weighted` / `fallback` 策略選 provider，
  權重可經 API / Admin 即時調整（不需重啟），每則回覆於 `Message.metadata` 記錄實際使用的模型
  （FR-015 / #17）。真實模型 SDK 仍可於 `get_provider` 抽象縫後替換，不需改動核心。
- **可切換回覆來源（Ollama / 模擬）**：以 `AI_PROVIDER` 環境變數切換回覆來源——`auto`（預設）
  偵測本機 Ollama 在線且有指定模型時用真實 LLM，否則回退模擬回覆；`ollama` / `simulated`
  可強制指定。偵測結果會快取，連線 / 逾時 / 無模型情境安全回退或標記失敗，不卡 `pending`，
  且不影響既有 API 契約（#24）。本機 LLM 延遲較高，SC-002 / SC-003 延遲指標僅適用模擬來源。
- **業務管理介面**：Django Admin 提供對話稽核與場景設定管理。
- **可觀測性**：可抽換 metrics seam 發送回覆延遲 / 狀態 / queue 積壓 / 失敗率，並由 beat 任務
  做失敗率告警（#20）；後端可換 Prometheus / StatsD 而不需改動發送點。
- **自動 API 文件**：drf-spectacular 產生 OpenAPI schema 與 Swagger UI。

## 技術堆疊

Python 3.14 · Django 6.0.6 · Django REST Framework 3.17.1 · Celery 5.6.3 · Redis 8 ·
PostgreSQL 18 · drf-spectacular · Docker Compose

## 專案文件

完整文件位於 [`docs/`](docs/README.md)，依目的分為五類：

| 分類 | 文件 |
|------|------|
| 需求與章程 | [專案章程與需求](docs/charter/project-charter.md) |
| 產品文件 | [使用說明](docs/product/user-guide.md) · [API 參考](docs/product/api-reference.md) |
| 維運文件 | [部署](docs/operations/deployment.md) · [基礎設施](docs/operations/infrastructure.md) · [災難復原](docs/operations/disaster-recovery.md) · [事故處理](docs/operations/incident-response.md) |
| 治理文件 | [治理 / 合規](docs/governance/governance.md) · [優化待辦](docs/governance/backlog.md) |
| 完工文件 | [架構設計](docs/completion/architecture.md) · [專案結案](docs/completion/project-closeout.md) |

工程規格（單一真實來源）位於 [`specs/001-ai-auto-reply/`](specs/001-ai-auto-reply/)：
`spec.md`、`plan.md`、`research.md`、`data-model.md`、`quickstart.md`、`contracts/openapi.yaml`。

---

## 快速開始

### 前置需求

Docker 與 Docker Compose（可選 `just` 任務執行器）。

### 啟動與初始化

```bash
# 1. 啟動完整堆疊（django + postgres + redis + celeryworker + celerybeat + flower + mailpit）
docker compose -f docker-compose.local.yml up

# 2. 套用遷移（另開終端機）
docker compose -f docker-compose.local.yml run --rm django python manage.py migrate

# 3. 建立超級使用者（供 Admin 與場景管理）
docker compose -f docker-compose.local.yml run --rm django python manage.py createsuperuser
```

使用 `just` 可簡化（預設 `COMPOSE_FILE=docker-compose.local.yml`）：

```bash
just up                    # 背景啟動
just manage migrate        # 執行 manage.py 指令
just manage createsuperuser
just logs                  # 追蹤日誌
just down                  # 停止
```

### 停止服務

```bash
# 前景啟動（docker compose up）時，於該終端機按 Ctrl+C 即可停止

# 停止並移除容器與網路（資料卷保留，資料不會遺失）
docker compose -f docker-compose.local.yml down

# 連同資料卷一併移除（清空資料庫等持久化資料，請謹慎使用）
docker compose -f docker-compose.local.yml down -v
```

服務埠：

| 服務 | URL | 說明 |
|------|-----|------|
| Swagger UI | http://localhost:8000/api/docs/ | 互動式 API 文件，**從這裡開始操作 API** |
| OpenAPI schema | http://localhost:8000/api/schema/ | 機器可讀的 OpenAPI（YAML），供 Postman/Insomnia 匯入或 SDK 產生；瀏覽器會直接下載檔案，人請改看上方 Swagger UI |
| Django Admin | http://localhost:8000/admin/ | 後台管理，以超級使用者登入 |
| Flower（Celery 監控） | http://localhost:5555 | 需 Basic Auth；帳密見 `.envs/.local/.django` 的 `CELERY_FLOWER_USER` / `CELERY_FLOWER_PASSWORD` |
| Mailpit（開發郵件） | http://localhost:8025 | 攔截開發環境寄出的郵件；初始為空，需先觸發寄信流程（如 `/accounts/signup/` 註冊或密碼重設）才會出現信件 |

> 本服務為後端 API，根路徑 `/` 目前為框架預設樣板頁，無實際功能；請由 Swagger UI（`/api/docs/`）或 Django Admin 操作。**對話介面**請使用獨立的 Next.js 前端應用（見下方[前端應用](#前端應用nextjs-spa)）。
>
> P1 流程需要一個 `is_default=True` 的場景；資料遷移 `0002_default_scenario` 建立預設場景，
> `0007_scenario_style_personas` 再將內建場景擴充為三種風格（`default` / `customer-support` / `technical`）。

### 試用核心流程

```bash
# 1. 取得 Token
curl -X POST http://localhost:8000/api/auth-token/ \
  -H "Content-Type: application/json" \
  -d '{"username": "<user>", "password": "<pass>"}'

# 2. 送出查詢
curl -X POST http://localhost:8000/api/conversations/ \
  -H "Authorization: Token <token>" -H "Content-Type: application/json" \
  -d '{"message": "如何重設我的密碼？"}'
# → 201 { "id": "<uuid>", "status": "pending", ... }

# 3. 輪詢取回回覆
curl http://localhost:8000/api/conversations/<uuid>/ \
  -H "Authorization: Token <token>"
# → 200 { "status": "completed", "messages": [user, assistant] }
```

完整使用說明（多輪對話、過濾、場景管理、Admin 操作）見
[產品使用說明](docs/product/user-guide.md)；端點契約見 [API 參考](docs/product/api-reference.md)。

### 啟用本機 Ollama 回覆（選用）

預設 `AI_PROVIDER=auto`：偵測到本機 [Ollama](https://ollama.com) 在線且已拉取指定模型時，
改用真實 LLM 產生回覆；否則自動回退模擬回覆。要啟用真實回覆：

```bash
ollama serve            # 啟動本機服務（預設 http://localhost:11434）
ollama pull llama3.2    # 拉取與 OLLAMA_MODEL 相符的模型（只需載入一次）
```

於 `.envs/.local/.django` 覆寫（皆有預設值，通常不需更動）：

| 變數 | 預設 | 說明 |
|------|------|------|
| `AI_PROVIDER` | `auto` | `auto` / `ollama`（強制真實）/ `simulated`（強制模擬） |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Ollama HTTP API 位址 |
| `OLLAMA_MODEL` | `llama3.2` | 使用的模型名稱 |
| `OLLAMA_TIMEOUT` | `12.0` | 生成請求逾時（秒）；整條重試鏈仍低於 Celery soft time limit |
| `OLLAMA_PROBE_TIMEOUT` / `OLLAMA_PROBE_TTL` | `2.0` / `60.0` | `auto` 模式偵測逾時與結果快取秒數 |

> Ollama 來源會略過多模型路由，但仍會套用所選場景的 `system_prompt`（以 `system` 欄位帶入），
> 因此 `default` / `customer-support` / `technical` 三個場景會產生不同風格的回覆。
>
> Docker 容器內存取宿主機的 Ollama 時，`OLLAMA_BASE_URL` 需改用
> `http://host.docker.internal:11434`。本機 LLM 延遲較高，SC-002 / SC-003 延遲指標僅適用模擬來源。

## API 端點總覽

| 方法 | 路徑 | 用途 | 權限 |
|------|------|------|------|
| POST | `/api/conversations/` | 送出查詢 | 已認證 |
| GET | `/api/conversations/` | 列出自己的對話（可過濾、分頁） | 已認證 |
| GET | `/api/conversations/{id}/` | 輪詢狀態與訊息 | 擁有者 |
| POST | `/api/conversations/{id}/messages/` | 追加一輪查詢 | 擁有者 |
| DELETE | `/api/conversations/{id}/` | 刪除對話（硬刪除，連帶移除訊息） | 擁有者 |
| GET | `/api/scenarios/` | 列出啟用中場景 | 已認證 |
| POST | `/api/scenarios/` | 建立場景 | staff |
| GET/PATCH | `/api/scenarios/{slug}/` | 檢視 / 更新場景 | 讀：已認證 / 寫：staff |

> 對話端點受每使用者流量限制；超限回 `429` + `Retry-After`（細節見 [API 參考 §6.1](docs/product/api-reference.md)）。

---

## 前端應用（Next.js SPA）

[`frontend/`](frontend/README.md) 是一個**獨立的 Next.js 16 + TypeScript 對話介面**，
以 decoupled SPA 架構透過 HTTP 串接上述 DRF API，取代手動以 `curl`／Swagger UI 操作。
獨立建置與部署，後端維持現狀。

- **認證**：以 DRF Token 為主（`POST /api/auth-token/` 取得後存於前端，隨請求帶上
  `Authorization: Token <token>`），不依賴同源 session/CSRF。
- **對話**：登入 → 選場景（來自 `/api/scenarios/`，可不選用預設）→ 送出訊息 → 顯示
  「思考中」並以約 1.5 秒間隔輪詢至 `completed`／`failed`（輪詢設次數上限避免打爆後端）。
- **對話清單側邊欄**：左側列出歷史對話，可重新開啟舊對話，或經確認後刪除（呼叫
  `DELETE /api/conversations/{id}/`）；刪除當前開啟的對話會自動回到全新對話。
- **錯誤處理**：`failed` 顯示友善訊息，不外露內部細節（呼應 FR-014）。
- **資料層**：TanStack Query 管理請求／輪詢／快取；Tailwind v4 樣式；Vitest + Testing
  Library 元件測試。

### 快速開始

```bash
cd frontend
npm install
cp .env.local.example .env.local          # 預設 NEXT_PUBLIC_API_BASE_URL=http://localhost:8000
npm run dev                                # http://localhost:3000
```

以後端使用者的 email + 密碼登入（沒有帳號時，於專案根目錄執行
`docker compose -f docker-compose.local.yml run --rm django python manage.py createsuperuser`）。
完整說明、腳本與部署見 [前端 README](frontend/README.md)。

### 後端 CORS 設定

decoupled 前端與後端為不同來源，需後端允許前端來源。已引入 `django-cors-headers`，
以環境變數 `DJANGO_CORS_ALLOWED_ORIGINS`（逗號分隔）明確列舉允許來源（正式環境**勿用
萬用字元**）。本地開發預設允許 `http://localhost:3000`，免額外設定即可開發。

```bash
# 僅在需覆寫預設時設定（.envs/.local/.django）
DJANGO_CORS_ALLOWED_ORIGINS=http://localhost:3000,http://127.0.0.1:3000
```

> 前端以 Token（Authorization 標頭）認證，不使用 cookie，故 `CORS_ALLOW_CREDENTIALS=False`。

---

## 開發

### 測試與覆蓋率

```bash
just pytest                                          # 全測試（容器內）
# 或：
uv run pytest
uv run coverage run -m pytest && uv run coverage html && uv run open htmlcov/index.html
```

測試涵蓋模型、服務、非同步任務（成功 / 失敗 → 重試 → failed）、API（驗證 / 認證 / 擁有權）、
Admin、併發、效能與 OpenAPI 煙霧測試。Phase 6 收尾覆蓋率達 100%（門檻 80%）。

### 型別檢查

```bash
uv run mypy maiagent_reply_platform
```

### Celery worker / beat

```bash
cd maiagent_reply_platform
uv run celery -A config.celery_app worker -l info     # worker
uv run celery -A config.celery_app beat               # 週期任務排程
```

> Celery 的 import 機制需在 `manage.py` 同層目錄執行。

### 程式碼品質

提交前請執行 pre-commit（ruff lint/format、django-upgrade 等），CI 會強制檢查；
任何 pre-commit 自動修正造成的 diff 都會使 CI 失敗。

```bash
pre-commit run --all-files
```

## 部署

本地、正式與文件三套 Docker Compose 設定，完整流程（環境變數、遷移、滾動更新 / 回滾、
CI/CD、檢查清單）見 [部署文件](docs/operations/deployment.md)，基礎架構拓樸見
[基礎設施文件](docs/operations/infrastructure.md)。

## 待辦與後續

附加挑戰與優化項目已開立 GitHub Issues：流量限制（#15）、全文檢索（#16）、多模型路由
（#17）、指數退避（#18）、可觀測性（#20）與本機 Ollama LLM 回覆（#24）皆已交付，
即時推播（#19）待辦；詳見 [優化待辦治理](docs/governance/backlog.md) 統一管理。

## License

MIT — 見 [LICENSE](LICENSE)。
