# 專案章程與需求文件（Project Charter & Requirements）

**專案名稱**：MaiAgent Reply Platform — Gen AI 自動回覆平台
**版本**：1.1.0　**狀態**：後端 MVP 已交付（P1–P3 完成）；解耦前端對話介面已交付（#25）
**最後更新**：2026-06-20

> 本文件為「需求與章程」類文件，說明專案的緣由、目標、範圍、成功標準與決策權責。
> 詳盡的功能需求（FR）與成功標準（SC）以
> [`specs/001-ai-auto-reply/spec.md`](../../specs/001-ai-auto-reply/spec.md) 為唯一權威來源；
> 本文件摘要其重點並補充章程層級資訊。

---

## 1. 背景與問題陳述

MaiAgent 專注於生成式 AI 平台，應用場景涵蓋客服與知識管理（KM）。核心需求是
**透過 AI 自動回覆使用者查詢**，並依不同場景（如客服詢問 vs. 內部知識查詢）套用不同的
預設設定與處理邏輯。

本專案以 `cookiecutter-django` 範本為基礎，建置一個展示下列能力的後端系統：

- 針對具體業務邏輯進行架構規劃
- 彈性的資料模型設計
- 非同步處理（模擬呼叫外部生成式 AI API）
- 安全且高效的 RESTful API 規劃

## 2. 專案目標（Objectives）

| 編號 | 目標 | 對應驗收 |
|------|------|----------|
| G1 | 使用者送出查詢後可非阻塞地取得 AI 生成回覆 | US1 / FR-001~008 |
| G2 | 業務人員可檢視、過濾、稽核歷史對話 | US2 / FR-010、FR-012 |
| G3 | 業務人員可管理場景設定並即時生效 | US3 / FR-009、FR-011 |
| G4 | 架構保留可擴充性（多模型路由、全文檢索） | US4/US5（延後）、可擴充性設計 |
| G5 | 兼顧安全性與效能 | FR-013、FR-014、SC-001、SC-006 |

## 3. 範圍（Scope）

### 3.1 本期交付範圍（In Scope）

- **US1（P1）對話提交與非同步回覆**：查詢即時落地、Celery 背景生成、輪詢取回。
- **US2（P2）業務人員稽核**：Django Admin 列表 / 過濾 / 單筆檢視。
- **US3（P3）場景設定管理**：場景 CRUD、單一預設場景不變式、`config` 結構驗證。

### 3.2 不在本期範圍（Out of Scope，已記錄為後續）

| 項目 | 對應 | 追蹤 |
|------|------|------|
| 多 AI 模型路由與動態權重 | US4 / FR-015 | [GitHub #17](https://github.com/hhhylaiii/maiagent_reply_platform/issues/17) |
| 對話全文檢索 | US5 / FR-016 | [GitHub #16](https://github.com/hhhylaiii/maiagent_reply_platform/issues/16) |
| 即時推播（取代輪詢） | OPT-001 | [GitHub #19](https://github.com/hhhylaiii/maiagent_reply_platform/issues/19) |

> **範圍更新（2026-06-20）**：原列為不在本期範圍的「對話前端 / UI」已於後端 MVP 後**獨立交付**
> （[GitHub #25](https://github.com/hhhylaiii/maiagent_reply_platform/issues/25)）：`frontend/` 為解耦的
> Next.js + TypeScript 對話 SPA，以 token 認證透過 HTTP 串接既有 DRF API（後端僅啟用 CORS、零破壞）。
> 業務管理介面仍以 Django Admin 滿足。詳見 [frontend/README.md](../../frontend/README.md)。

完整待辦治理見 [governance/backlog.md](../governance/backlog.md)。

## 4. 成功標準（Success Criteria 摘要）

| 編號 | 標準 | 目標值 |
|------|------|--------|
| SC-001 | 查詢提交確認並落地（回傳對話 ID） | < 1 秒 |
| SC-002 | 回覆於場景設定的生成視窗內可取回 | ≥ 95%（預設視窗 5000ms） |
| SC-003 | 外部 AI 失敗最終回報 `failed` 狀態 | 100%，不留 pending |
| SC-004 | 無效提交被拒且不建立對話紀錄 | 100% |
| SC-005 | 業務人員可定位並開啟任一對話 | < 30 秒 |
| SC-006 | 對話列表在 1 萬筆以上仍迅速回應 | 首頁即時 |

完整定義見 [`spec.md` § Success Criteria](../../specs/001-ai-auto-reply/spec.md)。

## 5. 利害關係人與角色（Stakeholders & RACI）

| 角色 | 職責 | 文件 / 介面 |
|------|------|-------------|
| 終端使用者（End User） | 送出查詢、檢視回覆 | Next.js 對話前端（#25）／REST API |
| 業務人員（Business Staff） | 稽核對話、調整場景設定 | Django Admin、Scenario API |
| 後端工程師 | 實作與維運核心流程 | 全部 |
| 平台 / 安全負責人 | 流量限制、稽核、合規 | [governance/](../governance/) |
| DevOps | 部署、基礎設施、事故處理 | [operations/](../operations/) |

決策權：架構與資料模型變更須經 PR Review；範圍變更須更新本章程與 `spec.md`。

## 6. 開發章程原則（Constitution）

專案遵循內部憲章 v1.4.0（見 `plan.md` § Constitution Check），核心原則：

1. **MVP 優先、不過度設計** — 僅保留 AI provider 一個抽象縫（為 P4 鋪路）。
2. **完整可執行** — 無 stub / TODO；模擬 AI 為完整實作而非佔位。
3. **尊重既有架構** — `conversations` app 對齊既有 `users` app 慣例。
4. **健壯性與安全** — 型別註記、無硬編碼機密、有界重試、UUID 主鍵防枚舉。
5. **測試同步** — 模型 / 任務 / API 測試與邏輯一同產出。
6. **清楚命名與英文文件** — 程式碼與 docstring 採英文。
7. **設計與待辦留存** — research / data-model / quickstart 留存，OPT 待辦治理。
8. **文件同步** — 行為、介面、設定變更須同步更新 specs / docs / README。

## 7. 假設與限制（Assumptions & Constraints）

- 外部生成式 AI 服務預設以**模擬**實作，並已可切換**本機 Ollama 真實 LLM**（#24）；雲端商用
  模型 SDK 的整合邊界仍保留可替換。
- 客戶端以**輪詢**取回回覆，即時推播延後（OPT-001）。
- 沿用 `cookiecutter-django` 既有設定分層、認證與非同步工具，不引入新框架。
- 系統存在單一**預設場景**，使 P1 流程在 P3 完成前即可運作。
- 「業務人員」為受信任的內部已認證操作者，與終端使用者區分。

## 8. 里程碑（Milestones）

| 階段 | 內容 | 狀態 |
|------|------|------|
| Phase 1 | 專案骨架與 app 註冊 | ✅ |
| Phase 2 | 資料層（Scenario / Conversation / Message） | ✅ |
| US1 (P1) | 提交與非同步回覆 | ✅ |
| US2 (P2) | Admin 稽核 | ✅ |
| US3 (P3) | 場景設定管理 | ✅ |
| Phase 6 | 收尾打磨（OpenAPI smoke、效能、併發測試、覆蓋率） | ✅ |
| 前端 (#25) | 解耦 Next.js 對話 SPA + 後端 CORS | ✅ |

交付與結案紀錄見 [completion/project-closeout.md](../completion/project-closeout.md)。
