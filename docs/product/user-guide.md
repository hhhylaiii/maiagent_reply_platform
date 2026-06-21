# 產品使用說明文件（User Guide）

> 本文件說明使用者如何操作系統。**終端使用者**可透過 **Next.js 對話前端**（最簡便，#25）
> 或**直接呼叫 REST API**；**業務人員**透過 **Django Admin** 稽核與管理。API 欄位層級的契約見
> [api-reference.md](api-reference.md)。

---

## 1. 系統概觀

MaiAgent Reply Platform 是一個生成式 AI 自動回覆後端。核心流程：

1. 使用者在某個**場景（Scenario）**下送出查詢。
2. 系統即時記錄查詢並回傳 `pending` 狀態（不阻塞）。
3. 背景 Celery 任務呼叫 AI（本機 Ollama 真實 LLM 或內建模擬回覆，視 `AI_PROVIDER` 而定）生成回覆並回寫對話。
4. 使用者**輪詢**對話端點，待狀態轉為 `completed` 即可取得回覆。

對話狀態機：

```
pending ──任務開始──▶ processing ──回覆寫入──▶ completed
                          │
                          └──重試耗盡──▶ failed
```

## 2. 終端使用者：透過對話前端使用（建議）

`frontend/` 是一個**解耦的 Next.js + TypeScript 對話介面**（#25），是終端使用者最簡便的入口，
免去手動 `curl`／Swagger：

1. 啟動前端（見 [frontend/README.md](../../frontend/README.md)）並開啟 `http://localhost:3000`。
2. 以後端使用者的 **email + 密碼**登入；前端取得 DRF token 後保存於瀏覽器，後續請求自動帶上
   `Authorization: Token <token>`。
3. 由下拉選單**選擇場景**（來自 `/api/scenarios/`，可不選用後端預設）。
4. 輸入訊息送出後顯示「Thinking…」，前端每約 1.5 秒輪詢直到回覆 `completed`／`failed`，
   並以對話氣泡呈現 user／assistant 訊息。`failed` 會顯示友善錯誤訊息（不外露內部細節，FR-014）。
5. 左側**對話清單側邊欄**保留歷史對話，可點選重新開啟；每筆可在確認後刪除（硬刪除，連帶
   移除訊息）。刪除當前開啟的對話會自動回到全新對話。

> 前端與後端為不同來源，需後端以 `DJANGO_CORS_ALLOWED_ORIGINS` 允許前端來源（本地預設已允許
> `http://localhost:3000`）。前端以 token（非 cookie）認證，故 `CORS_ALLOW_CREDENTIALS=False`。

需要程式化整合或進階操作時，可直接呼叫下節的 REST API。

## 3. 終端使用者：透過 API 使用

### 3.1 取得認證憑證

所有 API 需認證。以帳密換取 Token：

```bash
curl -X POST http://localhost:8000/api/auth-token/ \
  -H "Content-Type: application/json" \
  -d '{"username": "<email-or-username>", "password": "<password>"}'
# → { "token": "<your-token>" }
```

後續請求帶上標頭：`Authorization: Token <your-token>`。
（瀏覽器登入後亦可用 Session 認證直接操作 DRF browsable API。）

### 3.2 送出查詢

```bash
curl -X POST http://localhost:8000/api/conversations/ \
  -H "Authorization: Token <your-token>" \
  -H "Content-Type: application/json" \
  -d '{"message": "如何重設我的密碼？"}'
```

回應（201）：

```json
{
  "id": "3f9c…uuid",
  "scenario": "default",
  "status": "pending",
  "messages": [
    { "id": 1, "role": "user", "content": "如何重設我的密碼？", "created_at": "…" }
  ],
  "created_at": "…",
  "updated_at": "…"
}
```

- `message`：必填，1–4000 字元。空白或過長會回 400。
- `scenario`：選填的場景 slug。省略時套用系統**預設場景**；指定不存在或停用的場景回 400。
- **流量限制**：短時間送出過多查詢會回 `429 Too Many Requests`，此時請讀取回應的
  `Retry-After` 標頭（秒數），等待後再重試；被擋下的請求不會建立對話。預設上限為每分鐘 10 次、
  每小時 100 次（可由管理者調整，見 [API 參考 §6.1](api-reference.md)）。

### 3.3 輪詢取回回覆

以提交回傳的 `id` 查詢：

```bash
curl http://localhost:8000/api/conversations/<uuid>/ \
  -H "Authorization: Token <your-token>"
```

完成後回應（200）會多出一筆 `assistant` 訊息且 `status` 為 `completed`：

```json
{
  "id": "3f9c…uuid",
  "scenario": "default",
  "status": "completed",
  "messages": [
    { "role": "user", "content": "如何重設我的密碼？", "…": "…" },
    { "role": "assistant", "content": "[simulated-v1] Reply to: …", "…": "…" }
  ]
}
```

**輪詢建議**：每 0.5–1 秒輪詢一次，直到 `status` 為 `completed` 或 `failed`。
若為 `failed`，回覆不會產生，但**不會**洩漏內部錯誤細節（FR-014）。

### 3.4 多輪對話（追問）

在既有對話上追加一輪：

```bash
curl -X POST http://localhost:8000/api/conversations/<uuid>/messages/ \
  -H "Authorization: Token <your-token>" \
  -H "Content-Type: application/json" \
  -d '{"content": "那如果我忘記註冊信箱呢？"}'
```

對話狀態會重置為 `pending` 並重新觸發生成；接著如 3.3 輪詢即可。

### 3.5 列出自己的對話

```bash
curl "http://localhost:8000/api/conversations/?status=completed&page=1" \
  -H "Authorization: Token <your-token>"
```

- 只會列出**自己**的對話（他人對話不可見，retrieve 回 404）。
- 支援過濾參數：`status`、`scenario`（slug）。
- 分頁：每頁 20 筆（`page` 參數翻頁）。

### 3.6 刪除對話

```bash
curl -X DELETE http://localhost:8000/api/conversations/<id>/ \
  -H "Authorization: Token <your-token>"
```

- 成功回 `204 No Content`；為**硬刪除**，連帶移除該對話的所有訊息。
- 只能刪除**自己**的對話；刪他人或不存在的對話回 `404`。

### 3.7 查看場景

```bash
curl http://localhost:8000/api/scenarios/ \
  -H "Authorization: Token <your-token>"
```

任何已認證使用者皆可讀取場景清單（僅含啟用中場景）。

## 4. 業務人員：透過 Django Admin 使用

登入 `http://localhost:8000/<ADMIN_URL>/`（需 staff 權限帳號）。

### 4.1 稽核對話（Conversations）

- **列表欄位**：對話 ID、使用者、場景、狀態、建立 / 更新時間。
- **過濾器**：依 `status`、`scenario`、建立日期過濾；上方有日期階層（date hierarchy）。
- **搜尋**：可依使用者 email / 名稱，或**訊息內容全文檢索**搜尋（issue #16）。訊息內容
  使用 zhparser 中文斷詞 + 相關性排序，輸入中文關鍵字（如「延遲」）即可命中句中的詞；
  設定偏向高 recall，連**單一中文字**（如「退」「票」）與較少見詞彙也搜得到。結果依
  相關性高低排序，而非僅依時間。底層走 GIN 索引，於大量歷史對話下仍快速。
  - 註：純標點不列入索引；功能性極強的字詞 recall 雖高，但相對地也可能帶入較多弱相關結果。
- **單筆檢視**：展開即見完整訊息歷史（唯讀 inline），含 `error_detail`（僅 Admin 可見）。
- 對話**僅能由 API 產生**，Admin 不可新增、訊息 inline 不可編輯（稽核完整性）。

### 4.2 管理場景（Scenarios）

- **新增 / 編輯場景**：設定 `name`、`slug`（依 name 自動帶入）、`description`、`config`、
  `is_default`、`is_active`。
- **單一預設不變式**：將某場景設為 `is_default=True` 時，系統會自動取消其他場景的預設旗標，
  並由資料庫層 partial unique 約束保證至多一個預設。
- `config` 為 JSON 物件，驅動回覆生成，常用鍵見下節。

### 4.3 場景 `config` 可用鍵

| 鍵 | 型別 | 用途 |
|----|------|------|
| `system_prompt` | string | 場景的角色設定（persona），驅動回覆風格。Ollama 來源時送入 `/api/generate` 的專屬 `system` 欄位；模擬來源時前綴於回覆中以保留場景痕跡 |
| `simulated_reply` | string | 無 LLM 時模擬來源回傳的固定答覆，讓各場景即使在模擬模式也呈現可辨識的風格（內建三場景皆已設定） |
| `model_name` | string | 模擬回覆中標示的模型名（預設 `simulated-v1`） |
| `max_latency_ms` | int (0–60000) | 模擬延遲上限 |
| `simulate_latency` | bool | 是否注入延遲（測試用） |
| `force_failure` | bool | 強制觸發失敗路徑（測試用） |
| `routing` | object | 多模型路由區塊（見下節） |

> `config` 整體序列化後不可超過 10,000 bytes；未知鍵會被保留（前向相容擴充點）。

### 4.4 多模型路由（`config.routing`）

不同場景對模型需求不同（客服重速度與成本、知識管理重準確度）。在場景 `config` 加入 `routing`
即可依策略分流：

```json
{ "routing": { "strategy": "weighted",
  "providers": [ { "name": "gpt-4o", "weight": 90 }, { "name": "gpt-4o-mini", "weight": 10 } ] } }
```

- **strategy**：`default`（用第一個 provider）/ `weighted`（依權重分配流量，適合 A/B 與漸進式切換）/
  `fallback`（依序嘗試，前者失敗才換下一個）。
- **權重即時生效**：透過此頁的場景編輯或 API 調整 `weight` 後，新查詢立即依新權重路由，**不需重新部署**。
- **可追溯**：每則回覆會在 `Message.metadata.model_name` 記錄實際使用的模型，供事後分析路由效果。

> 模擬來源下，所有 provider 由模擬實作服務並以各自名稱標示，路由行為可端到端驗證。本機
> Ollama 來源（`AI_PROVIDER=auto|ollama`，#24）啟用時改用真實 LLM，此時統一使用設定的 Ollama
> 模型、略過上述場景**路由**（多模型分流）；但場景的 `system_prompt` 仍會生效——以 Ollama
> 的 `system` 欄位帶入，讓各場景產生不同風格。雲端商用模型 SDK 仍可於 `get_provider` 縫後替換。

## 5. 互動式 API 文件

服務啟動後，管理者帳號可瀏覽自動產生的 Swagger UI：

- **Swagger UI**：`http://localhost:8000/api/docs/`
- **OpenAPI schema**：`http://localhost:8000/api/schema/`

（預設僅 `IsAdminUser` 可存取，可於 `SPECTACULAR_SETTINGS` 調整。）
