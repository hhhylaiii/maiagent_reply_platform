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

取得 Token：`POST /api/auth-token/`，body `{ "username", "password" }`。

## 2. 端點總覽

| 方法 | 路徑 | 用途 | 權限 |
|------|------|------|------|
| POST | `/api/conversations/` | 送出查詢，建立對話 | 已認證使用者 |
| GET | `/api/conversations/` | 列出自己的對話（可過濾、分頁） | 已認證使用者 |
| GET | `/api/conversations/{id}/` | 輪詢對話狀態與訊息 | 對話擁有者 |
| POST | `/api/conversations/{id}/messages/` | 追加一輪查詢（多輪） | 對話擁有者 |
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

- `200 OK` — 對話物件（見 §3.5）。
- `404 Not Found` — ID 不存在，或屬於他人（以 404 而非 403，避免洩漏存在性）。

### 3.4 `POST /api/conversations/{id}/messages/` — 追加查詢

**Request Body**

| 欄位 | 型別 | 必填 | 規則 |
|------|------|------|------|
| `content` | string | 是 | 1–4000 字元 |

成功後對話 `status` 重置為 `pending` 並重新觸發生成。回傳 `201` + 對話物件。

### 3.5 Conversation 物件結構

```json
{
  "id": "uuid",
  "scenario": "default",
  "status": "pending | processing | completed | failed",
  "messages": [
    { "id": 1, "role": "user", "content": "…", "created_at": "ISO-8601" },
    { "id": 2, "role": "assistant", "content": "…", "created_at": "ISO-8601" }
  ],
  "created_at": "ISO-8601",
  "updated_at": "ISO-8601"
}
```

> **`error_detail` 永不外露**：失敗時的內部錯誤細節僅存於資料庫、僅 Admin 可見，
> 不會出現在任何 API 回應（FR-014）。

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

未知鍵允許通過（P4 多模型路由的前向相容擴充點）。違反規則回 `400`。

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

> 與資料模型對應的完整欄位定義見
> [`specs/001-ai-auto-reply/data-model.md`](../../specs/001-ai-auto-reply/data-model.md)。
