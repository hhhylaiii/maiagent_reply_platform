# API 參考文件（API Reference）

> 本文件描述對外 REST API 的端點、欄位與行為契約。
> **機器可讀的權威來源**為 [`specs/001-ai-auto-reply/contracts/openapi.yaml`](../../specs/001-ai-auto-reply/contracts/openapi.yaml)，
> 並於執行時由 drf-spectacular 從程式碼自動產生：
> `GET /api/schema/`（OpenAPI 3）、`GET /api/docs/`（Swagger UI）。

---

## 1. 基本資訊

| 項目 | 值 |
|------|----|
| Base URL | `/api/` |
| 認證 | Token（`Authorization: Token <token>`）或 Session |
| 預設權限 | `IsAuthenticated`（所有端點） |
| 內容型別 | `application/json` |
| 分頁 | PageNumberPagination，每頁 20 筆（`conversations` 列表） |
| 對話主鍵 | UUID（防枚舉）；場景主鍵 | slug |
| 流量限制 | 每使用者；提交端點雙層（每分鐘突發 + 每小時持續），讀取端點獨立額度。超限回 `429` + `Retry-After`（見 §6.1） |

取得 Token：`POST /api/auth-token/`，body `{ "username", "password" }`。

## 2. 端點總覽

| 方法 | 路徑 | 用途 | 權限 |
|------|------|------|------|
| POST | `/api/conversations/` | 送出查詢，建立對話 | 已認證使用者 |
| GET | `/api/conversations/` | 列出自己的對話（可過濾、分頁） | 已認證使用者 |
| GET | `/api/conversations/{id}/` | 輪詢對話狀態與訊息 | 對話擁有者 |
| POST | `/api/conversations/{id}/messages/` | 追加一輪查詢（多輪） | 對話擁有者 |
| DELETE | `/api/conversations/{id}/` | 刪除對話（硬刪除，連帶移除訊息） | 對話擁有者 |
| GET | `/api/scenarios/` | 列出啟用中場景 | 已認證使用者 |
| POST | `/api/scenarios/` | 建立場景 | staff（`IsAdminUser`） |
| GET | `/api/scenarios/{slug}/` | 檢視單一場景 | 已認證使用者 |
| PUT/PATCH | `/api/scenarios/{slug}/` | 更新場景設定 | staff（`IsAdminUser`） |

---

## 3. Conversations

### 3.1 `POST /api/conversations/` — 送出查詢

**Request Body**

| 欄位 | 型別 | 必填 | 規則 |
|------|------|------|------|
| `message` | string | 是 | 1–4000 字元 |
| `scenario` | string (slug) | 否 | 須為啟用中場景；省略則套用預設場景 |

**Responses**

- `201 Created` — 回傳對話物件（`status="pending"`，含建立的 user 訊息）。
- `400 Bad Request` — `message` 為空 / 過長，或 `scenario` 不存在 / 已停用。
- `401 Unauthorized` — 未認證。
- `429 Too Many Requests` — 超過提交流量限制（每分鐘突發或每小時持續）。**不會建立對話、不派生成任務**；回應帶 `Retry-After`（見 §6.1）。
- `503 Service Unavailable` — 未指定場景且系統無啟用中預設場景（伺服器設定問題，非客戶端錯誤）。

> 設計註記：外部 AI 呼叫發生在背景任務，故提交端點本身不會因上游失敗回 5xx；
> 上游失敗會以輪詢回應的 `status="failed"` 呈現。

### 3.2 `GET /api/conversations/` — 列出對話

**Query 參數**

| 參數 | 說明 |
|------|------|
| `status` | 過濾 `pending` / `processing` / `completed` / `failed` |
| `scenario` | 依場景 slug 過濾 |
| `page` | 分頁頁碼 |

**Response** `200 OK` — 分頁信封 `{ count, next, previous, results: [...] }`。
僅含 `request.user` 自己的對話。

### 3.3 `GET /api/conversations/{id}/` — 輪詢

**Response**

- `200 OK` — 對話物件（見 §3.6）。
- `404 Not Found` — ID 不存在，或屬於他人（以 404 而非 403，避免洩漏存在性）。
- `429 Too Many Requests` — 超過讀取流量限制（與提交額度分開計算）；回應帶 `Retry-After`。

### 3.4 `POST /api/conversations/{id}/messages/` — 追加查詢

**Request Body**

| 欄位 | 型別 | 必填 | 規則 |
|------|------|------|------|
| `content` | string | 是 | 1–4000 字元 |

成功後對話 `status` 重置為 `pending` 並重新觸發生成。回傳 `201` + 對話物件。
此端點與 §3.1 共用同一組提交流量額度；超限同樣回 `429`（不建立訊息、不派生成任務）。

### 3.5 `DELETE /api/conversations/{id}/` — 刪除對話

硬刪除指定對話。藉由 `Message.conversation` 的 `on_delete=CASCADE`，連帶移除該對話的
所有訊息（含全文檢索向量），不留孤兒資料；場景（`Scenario`）為 `PROTECT`，不受影響。

**Responses**

- `204 No Content` — 已刪除，無回應內容。
- `401 Unauthorized` — 未認證。
- `404 Not Found` — ID 不存在，或屬於他人（以 404 而非 403，避免洩漏存在性）。
- `429 Too Many Requests` — 超過讀取流量限制（與 §3.3 共用讀取額度）；回應帶 `Retry-After`。

> 競態註記：若在對話仍 `pending`／`processing` 時刪除，已排入佇列的生成任務會在取不到
> 對話時乾淨略過（記 info log，不視為失敗），不會產生孤兒回覆或任務錯誤噪音。

### 3.6 Conversation 物件結構

```json
{
  "id": "uuid",
  "scenario": "default",
  "status": "pending | processing | completed | failed",
  "messages": [
    { "id": 1, "role": "user", "content": "…", "metadata": {}, "created_at": "ISO-8601" },
    { "id": 2, "role": "assistant", "content": "…", "metadata": { "model_name": "gpt-4o" }, "created_at": "ISO-8601" }
  ],
  "created_at": "ISO-8601",
  "updated_at": "ISO-8601"
}
```

> **`error_detail` 永不外露**：失敗時的內部錯誤細節僅存於資料庫、僅 Admin 可見，
> 不會出現在任何 API 回應（FR-014）。

> **`metadata`（唯讀）**：路由溯源資訊。assistant 訊息帶 `model_name`——實際產生回覆的模型
> （模擬來源為場景路由選用的模型；Ollama 來源為 `OLLAMA_MODEL`），供事後 A/B 與成本分析
> （FR-015 / #17 / #24）。user 訊息為空物件 `{}`。

---

## 4. Scenarios

### 4.1 `GET /api/scenarios/` — 列出場景

回傳**陣列**（此端點不分頁），僅含 `is_active=True` 的場景。

### 4.2 `GET /api/scenarios/{slug}/` — 檢視

可取得停用中場景（供 staff 重新啟用）。回傳完整場景物件。

### 4.3 `POST /api/scenarios/` / `PUT|PATCH /api/scenarios/{slug}/` — 建立 / 更新

**權限**：僅 staff（`IsAdminUser`），否則 `403 Forbidden`。

**可寫欄位**

| 欄位 | 型別 | 規則 |
|------|------|------|
| `name` | string | 必填、唯一 |
| `slug` | string | 必填、唯一 |
| `description` | string | 選填 |
| `config` | object (JSON) | 須為物件、序列化 ≤ 10,000 bytes；已知鍵須符型別（見下） |
| `is_default` | bool | 設為 true 時自動取消其他預設（單一預設不變式） |
| `is_active` | bool | 停用後提交端點將拒絕該場景 |

**`config` 已知鍵驗證**

| 鍵 | 型別 / 範圍 |
|----|-------------|
| `system_prompt` | string |
| `model_name` | string |
| `simulate_latency` | bool |
| `force_failure` | bool |
| `max_latency_ms` | int，0–60000（明確拒絕 bool） |
| `routing` | object，多模型路由區塊（見下）|

**`config.routing` 多模型路由（FR-015 / #17）**

```json
{ "routing": { "strategy": "weighted",
  "providers": [ { "name": "gpt-4o", "weight": 90 }, { "name": "gpt-4o-mini", "weight": 10 } ] } }
```

| 欄位 | 規則 |
|------|------|
| `strategy` | `default`（首個 provider）/ `weighted`（依權重隨機）/ `fallback`（依序嘗試至成功） |
| `providers` | 非空陣列，至多 20 筆；每筆需有非空字串 `name`；`weight` 為 0–1,000,000 整數（選填，明確拒絕 bool）|

權重經 API / Admin 調整後即時生效（不需重啟）。其餘未知鍵仍允許通過（前向相容擴充點）。違反規則回 `400`。

> 場景另可帶 `system_prompt`（角色設定，驅動回覆風格）與 `simulated_reply`（無 LLM 時模擬來源回傳的固定答覆）。
> 兩者目前不在上表的型別驗證範圍（屬前向相容鍵），由回覆服務於生成時取用；內建三場景皆已預設。

**回覆來源切換：Ollama / 模擬（#24）**

回覆「來源」由伺服器端環境變數 `AI_PROVIDER` 決定，與場景 `config` 無關，因此**不影響上述 API 契約**：

| 模式 | 行為 |
|------|------|
| `auto`（預設） | 偵測本機 Ollama 在線且有 `OLLAMA_MODEL` 時用真實 LLM，否則回退模擬回覆（偵測結果快取）|
| `ollama` | 強制使用本機 Ollama；連線 / 逾時 / 無模型時，沿用既有重試與失敗標記流程（FR-008）|
| `simulated` | 強制使用模擬回覆，並套用上述 `config.routing` 多模型路由 |

> Ollama 為實際回覆來源時，`config.routing`（多模型路由）會被略過——路由是模擬期概念；
> 但場景的 `system_prompt` 仍會生效，會以 Ollama `/api/generate` 的專屬 `system` 欄位帶入，
> 使各場景產生不同回覆風格。assistant 訊息的 `metadata.model_name` 會記錄實際使用的 Ollama 模型名稱。
> 本機 LLM 延遲較高，**SC-002 / SC-003 延遲指標僅適用模擬來源**。所需環境變數見專案 README。

### 4.4 Scenario 物件結構

```json
{
  "slug": "default",
  "name": "Default",
  "description": "…",
  "config": { "system_prompt": "…", "model_name": "simulated-v1", "max_latency_ms": 5000 },
  "is_default": true,
  "is_active": true,
  "created_at": "ISO-8601",
  "updated_at": "ISO-8601"
}
```

---

## 5. 錯誤回應與狀態碼對照

| 狀態碼 | 情境 |
|--------|------|
| 400 | 輸入驗證失敗（空 / 過長訊息、未知場景、`config` 不合法） |
| 401 | 未提供有效認證 |
| 403 | 已認證但無權限（非 staff 寫入場景） |
| 404 | 對話不存在或非本人擁有 |
| 429 | 超過流量限制（提交雙層 / 讀取額度）；帶 `Retry-After` 標頭 |
| 503 | 無預設場景可套用（伺服器設定問題） |

DRF 標準錯誤格式為 `{ "detail": "…" }` 或欄位層級的 `{ "field": ["…"] }`；
回應**不含**內部例外堆疊或機密（FR-014）。

## 6. 安全與效能設計重點

- **認證 / 授權**：全端點 `IsAuthenticated`；對話依 `request.user` 過濾擁有權；
  場景寫入限 staff。
- **防枚舉**：對話以 UUID 為主鍵，避免序號式 ID 洩漏資料量或讓他人推測。
- **效能**：列表以 `select_related("scenario","user")` + `prefetch_related("messages")`
  避免 N+1；`Conversation(user, created_at)`、`Conversation(status)`、
  `Message(conversation, created_at)` 皆建索引；列表分頁（支撐 SC-006 的 1 萬筆）。
- **非阻塞**：提交僅落地 + 派工，回覆由背景任務生成（SC-001 < 1 秒）。
- **流量限制**：每使用者限流，保護外部 AI 成本與 Celery queue（FR-017，見 §6.1）。

### 6.1 流量限制（Rate Limiting）

每次提交都會派一個呼叫外部生成式 AI 的背景任務（即金錢成本），故提交端點採**雙層**限流；
讀取端點成本低，使用獨立且較寬鬆的額度。**限流計算的是「送出次數」**，提交後立即回 `pending`、
生成在背景非同步進行，故單次生成耗時不佔額度。

| Scope | 套用端點 | 預設額度 | 環境變數 |
|-------|----------|----------|----------|
| `conversation_submit_burst` | `POST /conversations/`、`POST /conversations/{id}/messages/` | `10/min` | `DRF_THROTTLE_SUBMIT_BURST` |
| `conversation_submit_sustained` | 同上 | `100/hour` | `DRF_THROTTLE_SUBMIT_SUSTAINED` |
| `conversation_read` | `GET /conversations/`、`GET /conversations/{id}/`、`DELETE /conversations/{id}/` | `120/min` | `DRF_THROTTLE_READ` |

- 提交端點同時受 burst 與 sustained 兩層約束，**任一層超限即回 `429`**，`Retry-After`
  取兩者較大的等待秒數。
- 超限請求在進入 view 邏輯前即被攔截，**不會建立 `Conversation`、不派 Celery 任務**。
- **分級（tier）**：每個 scope 可設定 `default` 與 `premium` 兩級額度（`*_PREMIUM` 環境變數，
  如 `DRF_THROTTLE_SUBMIT_BURST_PREMIUM=30/min`）。額度依使用者 tier 於每次請求動態解析；
  目前所有使用者皆為 `default`，未來在 user 模型上提供 `throttle_tier` 屬性即可啟用付費分級，
  毋須改動限流程式。

> 與資料模型對應的完整欄位定義見
> [`specs/001-ai-auto-reply/data-model.md`](../../specs/001-ai-auto-reply/data-model.md)。
