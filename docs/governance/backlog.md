# 優化待辦治理（Optimization Backlog）

> 依考題要求「列出能再優化的項目，並模擬開 Ticket 給同事請求支援」，本文件治理所有
> 延後項目與優化待辦。已開單項目以 GitHub Issue 為追蹤來源；尚未排程項目另列於 §2。

---

## 1. 已開單項目總表

| 編號 | 主題 | 類型 | 狀態 / 優先級 | GitHub Issue |
|------|------|------|---------------|--------------|
| OPT-003 | 提交端點流量限制（rate limiting） | 安全 | ✅ 已交付（FR-017） | [#15](https://github.com/hhhylaiii/maiagent_reply_platform/issues/15) |
| FR-016 / P5 | 對話記錄全文檢索 | 功能（附加挑戰） | ✅ 已交付（FR-016） | [#16](https://github.com/hhhylaiii/maiagent_reply_platform/issues/16) |
| FR-015 / P4 | 多 AI 模型路由與動態權重 | 功能（附加挑戰） | ✅ 已交付（#17） | [#17](https://github.com/hhhylaiii/maiagent_reply_platform/issues/17) |
| OPT-008 | Celery 重試加指數退避（exponential backoff） | 可靠度 | ✅ 已交付（FR-008） | [#18](https://github.com/hhhylaiii/maiagent_reply_platform/issues/18) |
| OPT-001 | 以推播取代輪詢回傳回覆 | UX / 效能 | P2 | [#19](https://github.com/hhhylaiii/maiagent_reply_platform/issues/19) |
| OPT-004 | Admin date_hierarchy 大資料量隱憂與監控 | 技術債 / 可觀測性 | ✅ 已交付 | [#20](https://github.com/hhhylaiii/maiagent_reply_platform/issues/20) |
| OPT-009 | 本機 Ollama LLM 回覆（偵測不到自動回退模擬） | 功能 / 整合 | ✅ 已交付 | [#24](https://github.com/hhhylaiii/maiagent_reply_platform/issues/24) |

> 上表的 OPT 編號沿用 `spec.md` 的「Optimization Backlog」命名；GitHub Issue 為實際追蹤與
> 指派同事的來源。

## 2. 規格中記錄但尚未開單的優化項

`spec.md` 另記錄下列待辦，於後續排程時再開單：

| 編號 | 主題 | 建議指派 |
|------|------|----------|
| OPT-002 | 提交冪等性（idempotency key），避免重送造成重複對話 | API owner |
| OPT-005 | 全文檢索後端（專用索引而非子字串比對） | Data/search owner |
| OPT-006 | 模型路由策略引擎（權重 / 路由設定與管理 UX） | AI platform owner |
| OPT-007 | 對話保留與封存政策（retention / archival） | Data governance owner |

## 3. 優先級判讀

- **已交付**：流量限制（#15 / OPT-003 / FR-017）已補上，提交端點具備每分鐘突發 +
  每小時持續限流，讀取端點另有獨立額度。多模型路由（#17 / FR-015）亦已交付，於預留的
  `get_provider(scenario)` 縫後實作 `default`/`weighted`/`fallback` 策略與權重即時調整。
- **P1**：考題附加挑戰已落地，展示可擴充性價值——架構刻意預留的擴充縫
  （`get_provider(scenario)`、`Message.search_vector`）使 #17 路由與 #16 全文檢索皆低成本交付。
- **P2**：可靠度與 UX 改善——指數退避（#18 / FR-008）已交付（重試間隔加上限封頂的
  全抖動指數退避，並區分可重試 / 不可重試錯誤）；推播（#19）待辦。
- **P3**：規模成長後才需處理的技術債——可觀測性（#20）已交付（reply 延遲 / 失敗率 /
  queue 積壓指標 + 失敗率告警 + `date_hierarchy` 退場條件文件）。
- **整合**：本機 Ollama LLM 回覆（#24）已交付，於 `get_provider` 縫前加入以 `AI_PROVIDER`
  控制的來源切換（`auto`/`ollama`/`simulated`），`auto` 偵測不到時安全回退模擬，沿用既有重試 /
  失敗流程（FR-008），不改 API 契約。

## 4. 與架構擴充點的對應

本期已刻意保留的擴充縫，使待辦項目可低成本落地（不需重構核心）：

| 待辦 | 擴充點 | 是否需 schema 變更 |
|------|--------|--------------------|
| 多模型路由（P4，✅ 已交付 #17） | `Scenario.config.routing` 區塊 + registry 路由策略，於 `get_provider` 縫後實作 | 否（用 `Message.metadata`）|
| 全文檢索（P5） | 於 `Message.content` 加搜尋索引（如 PostgreSQL SearchVector） | 是（加索引） |
| 推播取代輪詢 | API 層加 SSE / WebSocket，生成完成後推送 | 否 |
| 指數退避（✅ 已交付 #18） | `tasks.py` 重試迴圈加全抖動指數退避 + 錯誤分類 | 否 |
| 可觀測性（✅ 已交付 #20） | `conversations/services/metrics.py` seam + beat 任務指標 / 告警 | 否 |
| 本機 Ollama LLM（✅ 已交付 #24） | `get_provider` 縫前以 `AI_PROVIDER` 切換來源 + `OllamaReplyProvider` | 否 |

詳見 [`data-model.md` § Notes on Extensibility](../../specs/001-ai-auto-reply/data-model.md)。

## 5. 待辦治理流程

1. 新優化項先記錄於 `spec.md` 的 Optimization Backlog，並於此表登錄。
2. 排程時開立 GitHub Issue（含類型 / 優先級 / area 標籤、模擬指派同事）。
3. 動工時依「每項一分支一 PR」紀律處理（見 [governance.md §2](governance.md)）。
4. 交付後在此表保留 Issue 對照並標示已交付，避免已完成項目被誤讀為待辦。
5. 事故 Postmortem 產生的預防行動亦回灌至此 backlog。
