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

## 2. 模組劃分

```
maiagent_reply_platform/conversations/
├── models.py              # Scenario / Conversation / Message + Status/Role 列舉
├── admin.py               # 業務人員管理介面（FR-010, FR-011）
├── tasks.py               # Celery 任務 generate_ai_reply（重試 / 狀態轉換）
├── services/
│   ├── ai_client.py       # ReplyProvider 協定 + SimulatedReplyProvider + get_provider（P4 縫）
│   └── reply.py           # 編排：組 prompt、呼叫 provider、附加 assistant 訊息
├── api/
│   ├── serializers.py     # 讀 / 寫序列化器 + 邊界驗證
│   ├── throttling.py      # per-user / tier-aware 流量限制（FR-017）
│   └── views.py           # ConversationViewSet / ScenarioViewSet
├── migrations/            # 0001 初始 / 0002 預設場景 / 0003 單一預設約束
└── tests/                 # models / services / tasks / api / admin / 併發 / 效能 / openapi
```

各層職責：

| 模組 | 職責 |
|------|------|
| `api/views.py` | HTTP 邊界、驗證、擁有權過濾、派工 |
| `api/serializers.py` | 輸入驗證（訊息長度、場景、`config` 結構）、輸出塑形（隱藏 `error_detail`） |
| `api/throttling.py` | 提交端點 burst / sustained 雙層限流、讀取端點獨立額度、tier 擴充點 |
| `tasks.py` | 重試 / 失敗政策與狀態轉換（薄、可單元測試） |
| `services/reply.py` | 編排：建 prompt、呼叫 provider、附加 assistant 訊息 |
| `services/ai_client.py` | provider 協定與模擬實作；`get_provider` 為 P4 路由縫 |
| `admin.py` | 業務人員稽核與場景管理 |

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
| **Scenario** | BigAuto + 唯一 slug | `config`(JSON)、`is_default`、`is_active` | 驅動生成；單一預設不變式（save() + DB partial unique）；`config` 為 P4 擴充點 |
| **Conversation** | **UUID** | `user`、`scenario`(PROTECT)、`status`、`error_detail` | UUID 防枚舉；索引 `(user,created_at)`、`(status)`；`error_detail` 不外露 |
| **Message** | BigAuto | `role`(user/assistant)、`content` | 附加式（append-only），支援多輪；索引 `(conversation,created_at)` |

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
   `AIServiceError` 重試至 3 次後轉 `failed` 並記 `error_detail`。
3. **取回**（`retrieve`）：讀狀態 + 訊息；client 輪詢直到終態。

序列圖見 [`quickstart.md`](../../specs/001-ai-auto-reply/quickstart.md)。

## 5. 關鍵設計決策

| 決策 | 選擇與理由 |
|------|-----------|
| 對話建模為 session + messages | 支援多輪歷史與彈性擴充，貼合「會話歷史」需求 |
| 單一 Celery 任務 + **在任務內**重試 | 終態確定性記錄（eager 模式下 Celery 重試計數不可靠） |
| 模擬 provider 置於 `get_provider` 縫後 | 可替換真實服務、為 P4 多模型路由鋪路，且為**完整**實作非佔位 |
| UUID 對話主鍵 | 防枚舉，避免洩漏資料量 / 他人對話 ID |
| 場景以 slug 為外部鍵 | 人類可讀、穩定的 URL |
| 單一預設不變式雙重保障 | `save()` 先取消舊預設（單寫路徑）+ DB partial unique（擋併發） |

決策的替代方案評估見
[`research.md`](../../specs/001-ai-auto-reply/research.md)。

## 6. 健壯性與併發安全

- **非阻塞提交**：回覆於背景生成，提交端點不因上游失敗回 5xx（以 `failed` 狀態呈現）。
- **有界重試**：provider 失敗重試 3 次後落 `failed`，不留 pending（FR-008、SC-003）。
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

- **多模型路由（P4）**：擴充 `Scenario.config` 的 `routing` 區塊 + `get_provider`，
  **不需**改動核心呼叫端。
- **全文檢索（P5）**：於 `Message.content` 加搜尋索引（PostgreSQL SearchVector）；
  搜尋文字已隔離於 `Message`。
- **水平擴展**：Celery worker 無狀態可擴副本；web 層 gunicorn 多 worker。

擴充點與待辦對應見 [governance/backlog.md §4](../governance/backlog.md)。

## 9. 已知限制

- 回覆採輪詢取回（即時推播延後，OPT-001）。
- 外部 AI 為模擬實作（整合邊界已設計為可替換）。
- 可觀測性僅 Flower + 日誌（結構化日誌 / 追蹤待補，OPT-004）。
