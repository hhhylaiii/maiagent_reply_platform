# 專案文件總覽（Documentation Hub）

本目錄收錄 **MaiAgent Reply Platform（Gen AI 自動回覆平台）** 的完整專案文件，
依文件目的分為五大類。文件採「就源留存、單一真實來源」原則編寫：凡屬工程設計細節，
一律連結至 `specs/001-ai-auto-reply/` 既有規格，不在本目錄重複留存。

系統由 **DRF 後端**（核心；工程規格見 `specs/001-ai-auto-reply/`）與一個**解耦的 Next.js 對話前端**
（#25；獨立建置 / 部署，工程細節見 [`frontend/README.md`](../frontend/README.md)）組成。

## 文件分類索引

| 分類 | 目的 | 文件 |
|------|------|------|
| **需求與章程** | 為何做、做什麼、成功標準、範圍與決策權 | [charter/project-charter.md](charter/project-charter.md) |
| **產品文件** | 使用者如何使用、API 介面契約 | [product/user-guide.md](product/user-guide.md)、[product/api-reference.md](product/api-reference.md)、[frontend/README.md](../frontend/README.md)（對話前端） |
| **維運文件** | 如何部署、基礎架構、災難復原、事故處理 | [operations/](operations/) 下四份 |
| **治理文件** | 安全合規、設計決策紀錄、待辦治理 | [governance/governance.md](governance/governance.md)、[governance/backlog.md](governance/backlog.md) |
| **完工文件** | 專案構成、架構設計、交付與結案 | [completion/architecture.md](completion/architecture.md)、[completion/project-closeout.md](completion/project-closeout.md) |

## 維運文件清單

- [operations/deployment.md](operations/deployment.md) — 部署文件
- [operations/infrastructure.md](operations/infrastructure.md) — 基礎設施建構文件
- [operations/disaster-recovery.md](operations/disaster-recovery.md) — 災難復原文件
- [operations/incident-response.md](operations/incident-response.md) — 事故處理文件

## 文件編寫原則

依課程教材的三項要點：

1. **同目的文件僅留存一份** — 工程設計（資料模型、研究決策、API schema）以
   `specs/001-ai-auto-reply/` 為唯一來源，本目錄只連結、不複製。
2. **就源留存** — 文件與程式碼同庫（in-repo），隨版本控管演進，避免散落於外部平台。
3. **必須性** — 僅保留對開發、維運、治理、交付實際有用的文件。

## 工程規格來源（Single Source of Truth）

以下為 Spec-Driven 開發過程產出，屬工程設計的權威來源，本文件集多處引用：

| 規格文件 | 內容 |
|----------|------|
| [`specs/001-ai-auto-reply/spec.md`](../specs/001-ai-auto-reply/spec.md) | 功能需求（FR）、使用者故事、成功標準（SC）、範圍 |
| [`specs/001-ai-auto-reply/plan.md`](../specs/001-ai-auto-reply/plan.md) | 實作計畫、憲章檢核、專案結構 |
| [`specs/001-ai-auto-reply/research.md`](../specs/001-ai-auto-reply/research.md) | 技術決策與替代方案評估 |
| [`specs/001-ai-auto-reply/data-model.md`](../specs/001-ai-auto-reply/data-model.md) | 資料模型 |
| [`specs/001-ai-auto-reply/quickstart.md`](../specs/001-ai-auto-reply/quickstart.md) | 模組互動與本地驗證 |
| [`specs/001-ai-auto-reply/contracts/openapi.yaml`](../specs/001-ai-auto-reply/contracts/openapi.yaml) | OpenAPI 契約 |
