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

| 特性 | 說明 |
|------|------|
| **非同步回覆** | 提交不阻塞（SC-001 < 1 秒），回覆由 Celery 背景生成；可重試失敗以全抖動指數退避重試、不可重試錯誤快速失敗，終態落 `failed`（FR-008 / #18）。 |
| **彈性資料模型** | `Scenario` + `Conversation` + `Message`（附加式，支援多輪對話）。 |
| **安全設計** | 全端點需認證、對話依擁有權過濾、UUID 主鍵防枚舉、內部錯誤不外露。 |
| **流量限制** | 提交端點每使用者雙層限流（每分鐘突發 + 每小時持續，保護外部 AI 成本），讀取端點獨立額度；額度可由環境變數調整並支援付費分級（FR-017）。 |
| **場景風格化** | 每個場景以 `config.system_prompt` 設定角色（persona）驅動回覆風格——Ollama 來源時帶入 `/api/generate` 的 `system` 欄位，模擬來源時可用 `config.simulated_reply` 回傳固定答覆。內建三個場景：`default`（親切助理）/ `customer-support`（專業客服）/ `technical`（技術精簡），由遷移 `0007_scenario_style_personas` 種入。 |
| **多模型路由** | 場景 `config.routing` 依 `default` / `weighted` / `fallback` 策略選 provider，權重可經 API / Admin 即時調整（不需重啟），每則回覆於 `Message.metadata` 記錄實際使用的模型（FR-015 / #17）。真實模型 SDK 仍可於 `get_provider` 抽象縫後替換，不需改動核心。 |
| **可切換回覆來源（Ollama / 模擬）** | 以 `AI_PROVIDER` 環境變數切換回覆來源——`auto`（預設）偵測本機 Ollama 在線且有指定模型時用真實 LLM，否則回退模擬回覆；`ollama` / `simulated` 可強制指定。偵測結果會快取，連線 / 逾時 / 無模型情境安全回退或標記失敗，不卡 `pending`，且不影響既有 API 契約（#24）。本機 LLM 延遲較高，SC-002 / SC-003 延遲指標僅適用模擬來源。 |
| **業務管理介面** | Django Admin 提供對話稽核與場景設定管理。 |
| **可觀測性** | 可抽換 metrics seam 發送回覆延遲 / 狀態 / queue 積壓 / 失敗率，並由 beat 任務做失敗率告警（#20）；後端可換 Prometheus / StatsD 而不需改動發送點。 |
| **自動 API 文件** | drf-spectacular 產生 OpenAPI schema 與 Swagger UI。 |

---

## 實作項目總覽

本專案自 `cookiecutter-django` 範本衍生，完成考題**四項核心需求**，並額外交付**兩項附加挑戰**
與「**列出可優化項目 + 模擬開 Ticket**」交付物。下表對照考題要求與實際實作，方便快速審核。

| 考題要求 | 本專案實作 | 主要位置 |
|---|---|---|
| **核心需求 1．對話管理 model**（使用者 / 狀態 / 時間戳 / 內容） | `Scenario` / `Conversation` / `Message` 三層模型；`Conversation` 用 UUID 主鍵 + 狀態機 + 時間戳，`Message` 以附加式（append-only）支援多輪對話，並記錄每則回覆使用的模型 | [`conversations/models.py`](maiagent_reply_platform/conversations/models.py) |
| **核心需求 2．AI 自動回覆流程**（先記錄 → 非同步呼叫 → 回寫 → API 取回） | 提交先即時落地（`pending`），`transaction.on_commit` 派發 Celery 任務 → 服務層呼叫 AI provider 生成回覆 → 回寫並轉 `completed`；前端以輪詢取回 | [`tasks.py`](maiagent_reply_platform/conversations/tasks.py) · [`services/reply.py`](maiagent_reply_platform/conversations/services/reply.py) |
| **核心需求 3．API + 管理介面 + 安全性與效能**（提交 / 查詢 / 更新場景 + Admin） | DRF `ConversationViewSet`（提交、列表、輪詢、追加、刪除）與 `ScenarioViewSet`（CRUD）；Django Admin 提供對話稽核（唯讀訊息 inline）與場景管理。安全：全端點需認證、對話依擁有權隔離（他人對話回 404）、UUID 防枚舉、內部錯誤不外露（FR-014）；效能：雙層流量限制（FR-017）、`select_related` / `prefetch_related`、輕量列表序列化器、DB 索引 + GIN | [`api/views.py`](maiagent_reply_platform/conversations/api/views.py) · [`api/throttling.py`](maiagent_reply_platform/conversations/api/throttling.py) |
| **核心需求 4．可擴充性**（未來接更多模型 / 路由） | `ReplyProvider` Protocol + `get_provider(scenario)` 抽象縫 + `PROVIDER_REGISTRY`，新模型只需註冊不需改核心；錯誤處理區分可重試 / 不可重試並指數退避 | [`services/ai_client.py`](maiagent_reply_platform/conversations/services/ai_client.py) |
| **附加挑戰 1．進階搜尋**（全文檢索） | `Message.search_vector`（zhparser 中文分詞）+ GIN 索引 + DB 觸發器自動維護；Admin 以 `SearchRank` 排序關鍵字搜尋（#16） | [`migrations/0004_*`](maiagent_reply_platform/conversations/migrations/) · [`admin.py`](maiagent_reply_platform/conversations/admin.py) |
| **附加挑戰 2．多 AI 模型支持**（動態權重路由） | `default` / `weighted` / `fallback` 策略，權重經 API / Admin 即時調整免重啟，回覆記錄實際模型（#17） | [`services/ai_client.py`](maiagent_reply_platform/conversations/services/ai_client.py) |
| **交付物．可優化項目 + 模擬開 Ticket** | 優化待辦治理文件 + 實際 GitHub Issues（#15–#27），含類型 / 優先級 / 指派對象 | [`docs/governance/backlog.md`](docs/governance/backlog.md) |

> 工程實作以 PR / PR Review 流程進行（呼應考題「多人協作」情境）；每個功能對應一張 Issue 與一支
> 分支，附加挑戰與優化項目皆獨立開單追蹤。測試涵蓋模型、服務、非同步任務、API、Admin、併發與
> 效能，覆蓋率達 100%（門檻 80%）。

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

## Demo 快速指令

> 本區把 Demo 會用到的指令全部集中於此，依序貼上即可完成
> 「啟動 → 初始化 → 送查詢 → 取回 AI 回覆 → 前端 → 收尾」整個流程。
> 前置需求：Docker 與 Docker Compose（可選 `just` 任務執行器、`ollama`）。
> 指令中的 `<user>` / `<pass>` / `<token>` / `<uuid>` 請替換為實際值。

```bash
# 1) 啟動完整後端堆疊（django + postgres + redis + celery worker/beat + flower + mailpit）
docker compose -f docker-compose.local.yml up -d

# 2) 套用資料庫遷移（內含種入 3 個內建場景：default / customer-support / technical）
docker compose -f docker-compose.local.yml run --rm django python manage.py migrate

# 3) 建立超級使用者（供 Admin、場景管理、前端登入）
docker compose -f docker-compose.local.yml run --rm django python manage.py createsuperuser

# 4) 取得 API Token（帶入步驟 3 的帳密）
curl -X POST http://localhost:8000/api/auth-token/ \
  -H "Content-Type: application/json" \
  -d '{"username": "<user>", "password": "<pass>"}'

# 5) 送出查詢（即時回 pending，不阻塞 → 展示非同步流程）
curl -X POST http://localhost:8000/api/conversations/ \
  -H "Authorization: Token <token>" -H "Content-Type: application/json" \
  -d '{"message": "如何重設我的密碼？"}'
# → 201 { "id": "<uuid>", "status": "pending", ... }

# 6) 輪詢取回 AI 回覆（背景生成完成後 status=completed）
curl http://localhost:8000/api/conversations/<uuid>/ \
  -H "Authorization: Token <token>"
# → 200 { "status": "completed", "messages": [user, assistant] }

# 7) (可選) 指定場景送出，比較不同風格回覆
curl -X POST http://localhost:8000/api/conversations/ \
  -H "Authorization: Token <token>" -H "Content-Type: application/json" \
  -d '{"message": "我要退款", "scenario": "customer-support"}'

# 8) (可選) 對同一對話追加一輪（展示多輪對話）
curl -X POST http://localhost:8000/api/conversations/<uuid>/messages/ \
  -H "Authorization: Token <token>" -H "Content-Type: application/json" \
  -d '{"content": "那帳號被鎖住怎麼辦？"}'

# 9) (可選) 刪除對話（硬刪除，連帶移除訊息）
curl -X DELETE http://localhost:8000/api/conversations/<uuid>/ \
  -H "Authorization: Token <token>"

# 10) 啟動 Next.js 前端對話介面（另開終端機，最直覺的 Demo 方式）
cd frontend && npm install && cp .env.local.example .env.local && npm run dev
# → http://localhost:3000，以後端使用者 email + 密碼登入

# 11) 結束 Demo：停止並移除容器（資料卷保留，資料不遺失）
docker compose -f docker-compose.local.yml down
#    若要連同資料卷一併清除（清空資料庫，請謹慎）：上行末尾加 -v
```

### Demo 看點（瀏覽器導覽）

| 服務 | URL | Demo 看點 |
|------|-----|------|
| Swagger UI | http://localhost:8000/api/docs/ | 互動式 API 文件，**不寫 curl 也能操作 API**（建議從這裡開始） |
| Django Admin | http://localhost:8000/admin/ | 對話稽核（唯讀訊息 inline）、**中文全文檢索**、場景設定與路由權重管理 |
| OpenAPI schema | http://localhost:8000/api/schema/ | 機器可讀 OpenAPI（YAML），供 Postman / Insomnia 匯入或 SDK 產生（瀏覽器會直接下載） |
| Flower（Celery 監控） | http://localhost:5555 | 背景任務監控；Basic Auth 帳密見 `.envs/.local/.django` 的 `CELERY_FLOWER_USER` / `CELERY_FLOWER_PASSWORD` |
| Mailpit（開發郵件） | http://localhost:8025 | 攔截開發環境寄出的郵件；初始為空，需先觸發寄信流程（如註冊 / 密碼重設）才會出現信件 |

> 本服務為後端 API，根路徑 `/` 目前為框架預設樣板頁，無實際功能；對話介面請使用 Next.js 前端
> （步驟 10）或由 Swagger UI / Django Admin 操作。
>
> P1 流程需要一個 `is_default=True` 的場景；資料遷移 `0002_default_scenario` 建立預設場景，
> `0007_scenario_style_personas` 再將內建場景擴充為三種風格（`default` / `customer-support` / `technical`）。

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

啟動指令見上方 [Demo 快速指令](#demo-快速指令) 步驟 10（`npm install` → 設定
`.env.local`（預設 `NEXT_PUBLIC_API_BASE_URL=http://localhost:8000`）→ `npm run dev`，
開啟 http://localhost:3000）。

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

## AI 工具使用說明

依考題「開放資源」說明，本專案開發過程中使用了 AI 工具，使用方式如下：

- **主力開發：Claude Code**，並掛載 [Spec Kit](https://github.com/github/spec-kit) 作為規格驅動流程。動工前先以
  `/speckit.constitution` 訂定專案**憲章**作為所有 PR 審查的最高準則，再依
  `specify → plan → tasks → implement` 逐步推進，所有設計落在
  [`specs/001-ai-auto-reply/`](specs/001-ai-auto-reply/)。完整內容見
  [`.specify/memory/constitution.md`](.specify/memory/constitution.md)，八條核心原則簡述如下：
  - **I. MVP 優先、不過度設計**：只實作滿足需求的最小可行方案，禁止臆測性抽象與過早優化。
  - **II. 完整可執行**：禁止 `TODO`、空 `pass`、`NotImplementedError` 等假實作，宣稱支援的路徑都必須真的能跑。
  - **III. 尊重既有架構**：嚴格沿用 `cookiecutter-django` 的目錄結構與慣例，優先用框架原生機制，不隨意引入重量級依賴。
  - **IV. 健壯性與安全**：函式簽章一致使用型別註解、密鑰一律走環境變數、外部呼叫顯式捕捉例外並轉成合理 HTTP 狀態碼、錯誤不外露。
  - **V. TDD 與測試同步**：測試先行（RED→GREEN→REFACTOR）、測試衍生自需求而非實作；覆蓋率 80% 只是下限不可灌水，**修改既有測試前須經維護者明確同意**。
  - **VI. 清晰命名與英文文件**：命名與註解用清晰英文，註解解釋「為何」而非複述「做什麼」。
  - **VII. 設計與優化待辦文件化**：維護模組互動說明與可優化項目 backlog，延後的功能以可執行 ticket 記錄不可默默丟棄。
  - **VIII. 文件同步**：每次變更都須評估並同步受影響的文件（OpenAPI 契約、specs、docs、README、環境變數），文件漂移視為未完成不可合併。
- **TDD 開發**：嚴格遵循「先寫測試（RED）→ 最小實作（GREEN）→ 重構」流程，測試覆蓋率達門檻 80%。
- **程式碼審查**：以 `/code-review` skill 對變更做 Review，檢視品質、安全與潛在風險，再決定是否提交。
- **IDE：Antigravity IDE**，利用其提供的免費 quota 詢問不熟悉的部分，並交叉驗證 Claude Code 的判斷是否合理。
- **Claude Code Memory 規範**：以記憶固化開發紀律——必須先寫測試、嚴守紅燈到綠燈，
  且**任何既有測試的修改都需經本人明確同意**，避免為了過關而竄改測試（作弊行為）。

## License

MIT — 見 [LICENSE](LICENSE)。
