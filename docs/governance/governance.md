# 治理文件（Governance）

> 本文件記錄專案在安全合規、設計決策與品質治理上的實現狀況，以展現開發過程符合
> 內部憲章與安全要求。優化待辦的治理見 [backlog.md](backlog.md)。

---

## 1. 開發治理原則

專案遵循內部憲章 v1.4.0，所有變更須通過下列關卡（見
[`plan.md` § Constitution Check](../../specs/001-ai-auto-reply/plan.md)）：

| 原則 | 落實證據 |
|------|----------|
| MVP 優先、不過度設計 | 範圍限 P1–P3；唯一抽象縫為 AI provider（為 FR-009/P4 鋪路） |
| 完整可執行 | 無 stub / TODO；模擬 AI 為完整實作 |
| 尊重既有架構 | `conversations` app 對齊 `users` app；沿用 Celery / DRF / 設定分層 |
| 健壯性與安全 | 型別註記、無硬編碼機密、有界重試、UUID 主鍵 |
| 測試同步 | 模型 / 任務 / API / 併發 / 效能測試齊備 |
| 清楚命名與英文文件 | 程式碼與 docstring 英文 |
| 設計與待辦留存 | research / data-model / quickstart + OPT 待辦 |
| 文件同步 | 介面、設定、行為變更需同步更新 specs / docs / README |
| 分支與合併紀律 | 每個 User Story 一條短分支 + 一個 PR |

## 2. 變更管理流程

- **分支策略**：每個 User Story（US1/US2/US3）一條分支、一個 PR，便於審查。
- **PR Review**：模擬多人協作，所有變更經 PR 與 Review 合併至 `main`。
- **CI 關卡**：pre-commit（ruff / django-upgrade）+ pytest + 遷移檢查全綠才可合併
  （見 [deployment.md §7](../operations/deployment.md)）。
- **規格同步**：範圍 / 需求變更須同步更新 `spec.md` 與
  [charter](../charter/project-charter.md)。

合併歷史可由 `git log` 與 GitHub PR #7–#14、#22、#28 佐證。

## 3. 安全合規對照

對應內部安全檢查清單（合規佐證）：

| 安全要求 | 實現狀況 |
|----------|----------|
| 無硬編碼機密 | 機密經 `.envs/` 環境變數注入；`DJANGO_SECRET_KEY` 等不入版控 |
| 輸入驗證 | 序列化器於邊界驗證 `message`（1–4000 字元）、`scenario`、`config` 結構 |
| SQL 注入防護 | 全程使用 Django ORM 參數化查詢，無字串拼接 SQL |
| 認證 | DRF Session + Token；全端點預設 `IsAuthenticated` |
| 授權 | 對話依 `request.user` 過濾擁有權；場景寫入限 staff（`IsAdminUser`） |
| 防枚舉 | 對話以 UUID 為主鍵，避免序號式 ID 洩漏資料量 |
| 不洩漏敏感資料 | `error_detail` 不入 API 回應；失敗細節僅 Admin 可見（FR-014） |
| 非本人資源隔離 | 他人對話回 404（非 403），避免洩漏存在性 |
| **流量限制** | 已實作（FR-017 / OPT-003）：提交端點雙層 per-user 限流，讀取端點獨立額度，超限回 `429` + `Retry-After` |

> 流量限制已於 [GitHub #15](https://github.com/hhhylaiii/maiagent_reply_platform/issues/15)
> 交付；剩餘優化項見 [backlog.md](backlog.md)。

## 4. 安全回應協議

發現安全問題時：

1. 立即停止並評估影響。
2. 修復 CRITICAL 問題後才繼續。
3. 輪換任何可能外洩的機密（更新 `.envs/` 並重新部署）。
4. 全庫掃描同類問題。
5. 依 [incident-response.md §4](../operations/incident-response.md) 記錄與通報。

## 5. 設計決策紀錄（ADR 索引）

關鍵技術決策與替代方案評估留存於
[`research.md`](../../specs/001-ai-auto-reply/research.md)，摘要如下：

| 決策 | 選擇 | 理由摘要 |
|------|------|----------|
| D1 資料模型 | Scenario + Conversation + Message | 支援多輪歷史、彈性擴充 |
| D2 非同步機制 | 單一 Celery 任務 + 有界重試 | 沿用既有工具、非阻塞提交 |
| D3 外部 AI | 模擬 provider + 選擇縫 `get_provider`；以 `AI_PROVIDER` 切換本機 Ollama 真實 LLM（#24） | 預留縫已兌現：低成本接上真實服務並自動回退、為 P4 鋪路 |
| D4 對話主鍵 | UUID | 防枚舉（安全） |
| D5 授權模型 | IsAuthenticated + 擁有權過濾 + staff 限定 + Admin | 沿用既有認證、不過度設計 |
| D6 列表效能 | 分頁 + 索引 + select/prefetch | 支撐 SC-006 的 1 萬筆 |

## 6. 資料治理

- **資料保留 / 封存**：對話保留期與封存政策**尚未定義**，列為待辦（OPT-007），
  詳見 [backlog.md](backlog.md)。
- **個資考量**：對話內容與使用者關聯（email / name）屬個資，正式上線前應依當地法規
  （如個資法）定義保留期、存取控制與刪除權流程。
- **稽核**：對話為附加式、不可由 Admin 新增 / 編輯訊息，保障歷史完整性。

## 7. 品質治理

- **測試覆蓋率**：目標 80%+，現況覆蓋率已達 100%（見
  [completion/project-closeout.md](../completion/project-closeout.md)）。
- **測試類型**：單元（模型 / 服務）、整合（API / Admin）、併發、效能、OpenAPI 煙霧測試。
- **靜態檢查**：ruff（lint + format）、mypy（型別）、django-upgrade，經 pre-commit 與 CI 強制。

## 8. 合規佐證對應表

| 治理面向 | 佐證來源 |
|----------|----------|
| 需求可追溯 | `spec.md`（FR/SC）↔ 本文件 ↔ 測試 |
| 設計決策 | `research.md`、`data-model.md` |
| 變更紀錄 | Git log、GitHub PR #7–#14、#22、#28 |
| 已交付 / 待辦 | [backlog.md](backlog.md)、GitHub Issues #15–#20 |
| 安全實現 | 本文件 §3 |
