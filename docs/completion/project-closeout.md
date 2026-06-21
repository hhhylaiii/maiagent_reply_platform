# 專案結案文件（Project Close-out）

> 本文件為「完工文件」，總結交付成果、驗收對照、測試證據與移交資訊。
> 系統構成與設計見 [architecture.md](architecture.md)。

---

## 1. 交付摘要

MaiAgent Reply Platform 後端 MVP 已完成並交付核心範圍 **P1–P3**，以
`cookiecutter-django` 為基礎，新增單一 `conversations` app 承載：

- **US1（P1）** 對話提交與非同步 AI 回覆（含失敗 / 重試）
- **US2（P2）** 業務人員透過 Django Admin 稽核對話
- **US3（P3）** 場景設定管理（含單一預設不變式與 `config` 驗證）
- **OPT-003 / FR-017** 對話提交與讀取端點 per-user 流量限制

附加挑戰於核心交付後，循預留的擴充縫低成本落地：**P4 多模型路由（#17 / FR-015）** 與
**P5 全文檢索（#16 / FR-016）** 皆已交付。另於 `get_provider` 縫前加入**可切換回覆來源
（#24）**：以 `AI_PROVIDER` 控制 `auto`/`ollama`/`simulated`，`auto` 偵測到本機 Ollama 有可用
模型時改用真實 LLM、否則安全回退模擬，沿用既有重試 / 失敗流程且不改 API 契約。其餘優化項以
GitHub Issue 治理（見 [governance/backlog.md](../governance/backlog.md)）。

後端 MVP 之後另**獨立交付對話前端（#25）**：`frontend/` 為解耦的 Next.js + TypeScript SPA，
以 token 認證透過 HTTP 串接既有 DRF API，後端僅啟用 CORS（純增量、零破壞）。詳見
[architecture.md §10](architecture.md) 與 [frontend/README.md](../../frontend/README.md)。

## 2. 需求驗收對照（Traceability）

| 需求 | 實現 | 驗證 |
|------|------|------|
| FR-001 提交即落地 | `ConversationViewSet.create`（交易內建立對話 + user 訊息） | `tests/api/test_views.py` |
| FR-002 對話紀錄欄位 | `Conversation` / `Message` 模型 | `tests/test_models.py` |
| FR-003 非同步生成 | `generate_ai_reply` Celery 任務 + `on_commit` 派工 | `tests/test_tasks.py` |
| FR-004 回寫終態 | 任務轉 `completed` / `failed` 並附加 assistant 訊息 | `tests/test_tasks.py` |
| FR-005/006 提交 + 輪詢 + 狀態 | submit / retrieve 端點與 `status` 欄位 | `tests/api/test_views.py` |
| FR-007 邊界驗證 | 序列化器（訊息長度、場景、`config`） | `tests/api/test_views.py`、`test_scenarios.py` |
| FR-008 有界重試 → failed | 任務內指數退避重試 3 次（不可重試錯誤快速失敗）後落 `failed`（#18） | `tests/test_tasks.py`、`test_retry.py` |
| FR-009 預設場景 | `_default_scenario` + 資料遷移 `0002`（`0007` 擴充為三種風格場景） | `tests/api/test_views.py` |
| FR-010 Admin 稽核 | `ConversationAdmin`（列表 / 過濾 / inline） | `tests/test_admin.py` |
| FR-011 場景管理 | `ScenarioViewSet` + `ScenarioAdmin` | `tests/api/test_scenarios.py` |
| FR-012 分頁 | DRF PageNumberPagination（每頁 20） | `tests/test_performance.py` |
| FR-013 認證 / 授權 | `IsAuthenticated` + 擁有權過濾 + staff 限定 | `tests/api/test_views.py`、`test_scenarios.py` |
| FR-014 不洩漏 | 序列化器隱藏 `error_detail` | `tests/api/test_views.py` |
| FR-015 多模型路由 | `services/ai_client.py`（registry + 策略）、`Message.metadata` 溯源、`config_validation` 邊界驗證 | `tests/test_services.py`、`test_tasks.py`、`test_scenarios.py`、`test_admin.py` |
| FR-016 全文檢索 | `Message.search_vector`（zhparser）+ GIN 索引、Admin 相關度搜尋 | `tests/test_models.py`、`test_admin.py` |
| FR-017 流量限制 | `api/throttling.py` + `ConversationViewSet.get_throttles` | `tests/api/test_throttling.py` |
| #24 可切換回覆來源 | `services/ai_client.py`（`OllamaReplyProvider` + `AI_PROVIDER` 來源切換 + 快取探測；場景 `system_prompt` 以 Ollama `system` 欄位帶入，模擬來源支援 `simulated_reply` 固定答覆，遷移 `0007` 種三種風格場景）；任務對非 `AIServiceError` 兜底落終態 | `tests/test_services.py`、`tests/test_tasks.py`、`tests/test_reply.py` |

成功標準（SC-001~006）驗證集中於 `tests/test_performance.py` 與
`tests/api/test_openapi.py`（OpenAPI 煙霧測試）。

## 3. 測試證據

| 測試檔 | 範圍 |
|--------|------|
| `tests/test_models.py` | 模型規則、單一預設不變式、狀態 |
| `tests/test_services.py` | provider 協定 / 路由策略（weighted/fallback/防禦降級）/ `generate_reply` 編排 |
| `tests/test_tasks.py` | 非同步流程：成功路徑、失敗 → 重試 → failed |
| `tests/api/test_views.py` | 提交 / 列表 / 取回、驗證 400、認證 401/403、擁有權 404 |
| `tests/api/test_scenarios.py` | 場景 CRUD、staff 限定、`config` 驗證 |
| `tests/api/test_throttling.py` | 提交 burst / sustained 限流、讀取獨立額度、tier 擴充點 |
| `tests/test_admin.py` | Admin 列表 / 過濾 / 唯讀 inline / 搜尋去重 |
| `tests/test_performance.py` | 列表效能 / 分頁（SC-006） |
| `tests/api/test_openapi.py` | OpenAPI schema 煙霧測試 |

**測試覆蓋率**：Phase 6 收尾已將覆蓋率提升至 **100%**
（見 commit `b0fcaf5 test: add Phase 6 polish … coverage to 100%`），超過 80% 門檻。

執行方式：

```bash
just pytest                                   # 全測試
docker compose -f docker-compose.local.yml run --rm django coverage run -m pytest
docker compose -f docker-compose.local.yml run --rm django coverage report
```

## 4. 開發過程紀錄

模擬多人協作，以 PR / PR Review 推進，每個 User Story 一條短分支一個 PR：

| PR | 內容 |
|----|------|
| #7 | 資料層與 app 骨架（Phase 1–2） |
| #8 | US1 提交與非同步回覆 |
| #11 | US2 Admin 稽核 |
| #12 | US3 場景設定管理 |
| #13 | 單一預設原子性 + `config` schema 驗證 |
| #14 | Phase 6 收尾：OpenAPI 煙霧、效能、併發測試、覆蓋率 100% |
| #28 | OPT-003 / FR-017：對話端點 per-user 流量限制 |
| #29 | FR-016 / #16：zhparser 全文檢索（Admin 相關度搜尋） |
| #33 | FR-015 / #17：多 AI 模型路由與動態權重 |
| #34 | #18 / #20：Celery 指數退避重試與回覆可觀測性 |
| #35 | #25 解耦 Next.js 對話前端 + 後端 CORS |
| #24 | #24：本機 Ollama LLM 回覆來源切換（偵測不到自動回退模擬） |

完整歷史見 `git log` 與 GitHub PR。

## 5. 交付物清單

| 類別 | 交付物 |
|------|--------|
| 程式碼 | `maiagent_reply_platform/conversations/`（models / api / tasks / services / admin） |
| 前端 (#25) | `frontend/`（Next.js + TypeScript 對話 SPA；含元件 / API client / 測試 / README） |
| 設定接線 | `config/api_router.py`、`config/settings/`（含 #25 CORS 設定） |
| 資料遷移 | `conversations/migrations/0001–0006`（含 search_vector、metadata、observability beat 排程） |
| 工程規格 | `specs/001-ai-auto-reply/`（spec / plan / research / data-model / quickstart / openapi） |
| 專案文件 | `docs/`（章程 / 產品 / 維運 / 治理 / 完工五類） |
| 容器 / 部署 | `docker-compose.{local,production,docs}.yml`、`compose/` |
| CI | `.github/workflows/ci.yml` |
| 已交付 / 待辦 | GitHub Issues：#15 / #16 / #17 / #18 / #20 / #24 已交付，即時推播 #19 待辦 |

## 6. 已知限制與後續

- 回覆採輪詢（即時推播延後，OPT-001 / #19）。
- 外部 AI 預設為模擬，亦可切換本機 Ollama 真實 LLM（#24，`AI_PROVIDER=auto|ollama|simulated`）；
  雲端商用模型 SDK 的整合邊界仍保留可替換（`get_provider` 縫）。
- 回覆任務指標 + 失敗率告警已交付（#20）；分散式追蹤與正式 dashboard 後端待補（OPT-004）。
- 資料保留 / 封存政策待定義（OPT-007）。

完整待辦與優先級見 [governance/backlog.md](../governance/backlog.md)。

## 7. 移交（Handover）

- **快速上手**：[product/user-guide.md](../product/user-guide.md)、
  [`specs/001-ai-auto-reply/quickstart.md`](../../specs/001-ai-auto-reply/quickstart.md)
- **前端（#25）**：[frontend/README.md](../../frontend/README.md)、[architecture.md §10](architecture.md)
- **部署 / 維運**：[operations/](../operations/)
- **架構理解**：[architecture.md](architecture.md)
- **接手待辦**：[governance/backlog.md](../governance/backlog.md) → GitHub Issues
