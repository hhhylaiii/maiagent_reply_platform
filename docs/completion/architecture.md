# 架構與設計文件（Architecture & Design）

> 本文件為「完工文件」之一，完整描述系統構成、模組劃分、資料模型與設計考量，
> 供後續維護者快速理解全貌。工程細節以
> [`specs/001-ai-auto-reply/`](../../specs/001-ai-auto-reply/) 為權威來源，本文件彙整重點。

---

## 1. 系統定位

以 `cookiecutter-django` 為基礎的生成式 AI 自動回覆後端。單一新增 app
`conversations` 承載全部功能，對齊既有 `users` app 的慣例（per-feature app）。

技術堆疊：Python 3.14、Django 6.0.6、DRF 3.17.1、Celery 5.6.3 + Redis 8、
PostgreSQL 18、drf-spectacular（OpenAPI）。

對外另有一個**解耦的前端對話介面**（#25，見 [§10](#10-前端解耦-spa)）：獨立的 Next.js + TypeScript
SPA，以 token 認證透過 HTTP 串接本後端 API。後端僅為此啟用 CORS，本身維持 API-only、零破壞。

## 2. 模組劃分

```
maiagent_reply_platform/conversations/
├── models.py              # Scenario / Conversation / Message + Status/Role 列舉
├── admin.py               # 業務人員管理介面（FR-010, FR-011）
├── tasks.py               # Celery 任務 generate_ai_reply（重試 / 狀態轉換）
├── services/
│   ├── ai_client.py       # ReplyProvider 協定 + provider registry + 路由策略 + get_provider
│   ├── config_validation.py # 共用 routing config 驗證器（API 與 Admin 共用）
│   └── reply.py           # 編排：傳使用者訊息 + 場景 config 給 provider、附加 assistant 訊息（記錄模型）
├── api/
│   ├── serializers.py     # 讀 / 寫序列化器 + 邊界驗證（含 routing）
│   ├── throttling.py      # per-user / tier-aware 流量限制（FR-017）
│   └── views.py           # ConversationViewSet / ScenarioViewSet
├── migrations/            # 0001 初始 / 0002 預設場景 / 0003 單一預設約束 / 0004 全文檢索 / 0005 Message.metadata / 0006 可觀測性 beat / 0007 場景風格 persona
└── tests/                 # models / services / tasks / api / admin / 併發 / 效能 / openapi
```

各層職責：

| 模組 | 職責 |
|------|------|
| `api/views.py` | HTTP 邊界、驗證、擁有權過濾、派工 |
| `api/serializers.py` | 輸入驗證（訊息長度、場景、`config` 結構）、輸出塑形（隱藏 `error_detail`） |
| `api/throttling.py` | 提交端點 burst / sustained 雙層限流、讀取端點獨立額度、tier 擴充點 |
| `tasks.py` | 重試 / 失敗政策與狀態轉換（薄、可單元測試） |
| `services/reply.py` | 編排：以使用者訊息為 prompt、場景 `config`（含 `system_prompt` persona）交給 provider、附加 assistant 訊息（於 `metadata` 記錄實際模型） |
| `services/ai_client.py` | provider 協定、registry（name→class）與 `default`/`weighted`/`fallback` 路由；`get_provider` 先依 `AI_PROVIDER` 選來源（`auto`/`ollama`/`simulated`，含快取探測的 `OllamaReplyProvider`，#24；Ollama 以 `system` 欄位帶入場景 persona），再依 `config.routing` 選 provider；模擬來源支援 `simulated_reply` 固定答覆 |
| `services/config_validation.py` | routing config 驗證器（中性 `ValueError`），序列化器與 Admin form 共用以一致把關 |
| `admin.py` | 業務人員稽核與場景管理（`ScenarioAdminForm` 對 routing 做同等驗證） |

## 3. 資料模型

```
User (AUTH_USER_MODEL) 1───* Conversation *───1 Scenario
                                  │
                                  1
                                  │
                                  *
                               Message
```

| 實體 | 主鍵 | 重點欄位 | 設計考量 |
|------|------|----------|----------|
| **Scenario** | BigAuto + 唯一 slug | `config`(JSON)、`is_default`、`is_active` | 驅動生成；單一預設不變式（save() + DB partial unique）；`config.routing` 驅動多模型路由 |
| **Conversation** | **UUID** | `user`、`scenario`(PROTECT)、`status`、`error_detail` | UUID 防枚舉；索引 `(user,created_at)`、`(status)`；`error_detail` 不外露 |
| **Message** | BigAuto | `role`(user/assistant)、`content`、`metadata`(JSON) | 附加式（append-only），支援多輪；assistant 訊息 `metadata` 記錄實際模型；索引 `(conversation,created_at)` |

狀態機：

```
pending ──任務開始──▶ processing ──回覆寫入──▶ completed
                          └──重試耗盡──▶ failed
```

完整欄位定義見
[`data-model.md`](../../specs/001-ai-auto-reply/data-model.md)。

## 4. 核心流程（提交 → 生成 → 取回）

1. **提交**（`ConversationViewSet.create`）：驗證 → 解析場景（slug 或預設）→
   單一交易內建立 `Conversation(pending)` + `Message(user)` →
   `transaction.on_commit` 派工（避免 commit/enqueue 競態）→ 立即回 201（pending）。
2. **生成**（`generate_ai_reply` worker）：若已 `completed` 則跳過（冪等）→ 轉 `processing`
   → `generate_reply` 呼叫 `get_provider(scenario)` → 附加 assistant 訊息 → 轉 `completed`；
   可重試的 `AIServiceError` 以全抖動指數退避重試至 3 次，不可重試者（4xx 類）快速失敗，
   終態轉 `failed` 並記 `error_detail`（#18）。
3. **取回**（`retrieve`）：讀狀態 + 訊息；client 輪詢直到終態。

序列圖見 [`quickstart.md`](../../specs/001-ai-auto-reply/quickstart.md)。

## 5. 關鍵設計決策

| 決策 | 選擇與理由 |
|------|-----------|
| 對話建模為 session + messages | 支援多輪歷史與彈性擴充，貼合「會話歷史」需求 |
| 單一 Celery 任務 + **在任務內**重試 | 終態確定性記錄（eager 模式下 Celery 重試計數不可靠） |
| provider registry + 策略路由置於 `get_provider` 縫後 | 場景依 `config.routing` 選模型（權重 / fallback），可即時調權重、可替換真實服務，且為**完整**實作非佔位 |
| UUID 對話主鍵 | 防枚舉，避免洩漏資料量 / 他人對話 ID |
| 場景以 slug 為外部鍵 | 人類可讀、穩定的 URL |
| 單一預設不變式雙重保障 | `save()` 先取消舊預設（單寫路徑）+ DB partial unique（擋併發） |

決策的替代方案評估見
[`research.md`](../../specs/001-ai-auto-reply/research.md)。

## 6. 健壯性與併發安全

- **非阻塞提交**：回覆於背景生成，提交端點不因上游失敗回 5xx（以 `failed` 狀態呈現）。
- **有界重試 + 退避**：可重試的 provider 失敗以全抖動指數退避（上限封頂）重試 3 次後落 `failed`，
  不可重試錯誤直接落 `failed`，皆不留 pending（FR-008、SC-003、#18）。
- **併發安全**：已 `completed` 的對話會被跳過；回覆以**新列附加**（不覆寫）；狀態為單次受控寫入，
  故重疊任務不會交錯或覆蓋已完成回覆。
- **on_commit 派工**：確保 worker 不在資料列可見前取走任務。

## 7. 安全與效能

| 面向 | 措施 |
|------|------|
| 認證 / 授權 | 全端點 `IsAuthenticated`；對話依擁有權過濾；場景寫入限 staff |
| 防枚舉 | UUID 主鍵；他人對話回 404 |
| 不洩漏 | `error_detail` 不入 API 回應 / 日誌（FR-014） |
| 輸入驗證 | 序列化器邊界驗證訊息長度、場景、`config` 型別 / 大小 |
| 流量限制 | 提交端點 per-user 雙層限流（burst + sustained），讀取端點獨立額度，支援 env 調整與 tier override（FR-017） |
| 效能 | 分頁、索引、`select_related` + `prefetch_related` 防 N+1（SC-006） |

## 8. 可擴充性（Extensibility）

- **多模型路由（P4 / #17，已交付）**：`Scenario.config.routing` 以 `default`/`weighted`/`fallback`
  策略驅動 `get_provider`，權重經 API / Admin 即時生效；真實模型 SDK 只需在 `PROVIDER_REGISTRY`
  註冊（name→class）即可，**不需**改動核心呼叫端。
- **全文檢索（P5 / #16，已交付）**：`Message.search_vector`（zhparser `chinese`）+ GIN 索引支撐
  Admin 對話搜尋與相關度排序。
- **可觀測性指標（P3 / #20，已交付）**：可抽換的 metrics seam（`services/metrics.py`）發送回覆延遲 /
  狀態 / queue 積壓 / 失敗率，並由 beat 任務做失敗率告警；後端可換 Prometheus/StatsD 而不改發送端。
- **水平擴展**：Celery worker 無狀態可擴副本；web 層 gunicorn 多 worker。

擴充點與待辦對應見 [governance/backlog.md §4](../governance/backlog.md)。

## 9. 已知限制

- 回覆採輪詢取回（即時推播延後，OPT-001）。
- 外部 AI 預設為模擬，亦可切換本機 Ollama 真實 LLM（#24）；雲端商用模型 SDK 的整合邊界
  仍保留可替換（`get_provider` 縫 + `PROVIDER_REGISTRY`）。
- 任務指標已以結構化日誌 seam 發送並具失敗率告警（#20）；分散式追蹤（tracing）仍待補（OPT-004）。

## 10. 前端（解耦 SPA）

`frontend/`（#25）是與後端**分離建置、分離部署**的 Next.js 16 + TypeScript 對話介面，
取代手動 `curl`／Swagger 操作。工程細節以 [`frontend/README.md`](../../frontend/README.md) 為權威來源，
本節僅彙整其與後端的整合面：

| 面向 | 說明 |
|------|------|
| 架構 | App Router SPA；TanStack Query 管理請求／輪詢／快取；Tailwind v4 樣式；Vitest + Testing Library 測試 |
| 認證 | `POST /api/auth-token/`（email 以 `username` 欄位送出）取得 DRF token，存於 `localStorage`，每次請求帶 `Authorization: Token <token>`；不依賴 cookie/CSRF；401 即清 token 並導回登入 |
| 對話流程 | 登入 → 選場景（`/api/scenarios/`，可用後端預設）→ 送出訊息 → 約 1.5 秒輪詢至 `completed`／`failed`（輪詢設次數上限，避免打爆後端）；`failed` 顯示友善訊息（不外露細節，FR-014） |
| 跨來源 | 後端 `CORS_ALLOWED_ORIGINS` 明確列舉允許來源（不用萬用字元）、`CORS_ALLOW_CREDENTIALS=False`；本地預設允許 `http://localhost:3000`（見 [infrastructure.md §2](../operations/infrastructure.md)、[deployment.md](../operations/deployment.md)） |

> 後端對前端僅有的增量為 CORS 設定（`config/settings/{base,local}.py`），其餘 API 契約不變。
