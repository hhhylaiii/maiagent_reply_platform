# 事故處理文件（Incident Response Runbook）

> 本文件為營運值班的事故偵測、分級、處理與事後檢討手冊。資料層級的還原見
> [disaster-recovery.md](disaster-recovery.md)。

---

## 1. 事故分級

| 等級 | 定義 | 範例 | 回應時間 |
|------|------|------|----------|
| **SEV-1** | 全面中斷 / 資料風險 | API 全掛、資料庫不可用、資料損毀 | 立即 |
| **SEV-2** | 核心功能受損 | 回覆生成全面停擺（worker 死亡）、提交端點大量 5xx | < 30 分鐘 |
| **SEV-3** | 局部 / 降級 | 回覆延遲升高、單一場景異常 | < 4 小時 |
| **SEV-4** | 輕微 / 無立即影響 | 偶發失敗、非關鍵告警 | 次一工作日 |

## 2. 通用處理流程

```
偵測 → 分級 → 止血(緩解) → 定位根因 → 修復 → 驗證 → 事後檢討(Postmortem)
```

1. **確認影響面**：哪些端點 / 使用者 / 場景受影響。
2. **止血優先**：先恢復服務（重啟、回滾、擴容），再追根因。
3. **保留證據**：保存日誌、Flower 任務狀態、相關對話 `error_detail`。
4. **溝通**：依 SEV 等級通知利害關係人（見 §6）。
5. **記錄**：開立事故單，事後補 Postmortem。

## 3. 常見事故與排查手冊

### 3.1 回覆一直停在 `pending` / `processing`

**可能原因**：Celery worker 未運作、無法連線 Redis、任務遺失。

```bash
# 檢查 worker 與佇列
docker compose -f docker-compose.production.yml logs --tail=200 celeryworker
# Flower 檢視任務狀態
open http://<host>:5555
# 檢查 Redis 連線
docker compose -f docker-compose.production.yml exec redis redis-cli ping   # 應回 PONG
```

**處置**：重啟 worker；Redis 異常則依 [DR §5 Redis 遺失](disaster-recovery.md) 重派非終態對話。

### 3.2 提交端點回 503（No default scenario）

**原因**：未指定場景且系統無啟用中的預設場景。

**處置**：於 Admin 確保存在 `is_default=True` 且 `is_active=True` 的場景；
資料遷移 `0002_default_scenario` 應已建立，若遭刪除則重新建立。

### 3.3 對話大量 `failed`

**原因**：provider 持續拋出可重試 `AIServiceError`（指數退避重試 3 次後轉 `failed`），
或拋出不可重試錯誤（4xx 類，快速失敗），或某場景 `config.force_failure=true` 被誤設。
失敗率超標時 `check_failure_rate` 會發出 WARNING 告警（`reply.failure_rate` 指標，#20）。

```bash
# 由 Admin 檢視 error_detail（僅 Admin 可見，不外露）
# 或查詢失敗對話分佈
docker compose ... run --rm django python manage.py shell -c \
  "from maiagent_reply_platform.conversations.models import Conversation, Status; \
   print(Conversation.objects.filter(status=Status.FAILED).count())"
```

**處置**：檢查相關場景 `config`；接真實 provider 後檢查上游可用性 / 額度。

### 3.4 列表 / Admin 變慢

**原因**：資料量成長、缺索引、Admin `date_hierarchy` 在巨量資料下的聚合成本。

**處置**：確認查詢走索引（`user,created_at` / `status`）；對話量達百萬級時，依
[infrastructure.md §9](infrastructure.md) 記載的退場條件移除 Admin `date_hierarchy` 或改用預先彙總報表
（#20 已交付退場條件文件）。

### 3.5 API 全面 5xx / 服務不可用（SEV-1）

```bash
docker compose -f docker-compose.production.yml ps        # 容器狀態
docker compose -f docker-compose.production.yml logs --tail=200 django
```

**處置**：止血優先 — 回滾至前一版映像並重啟；資料層問題轉
[disaster-recovery.md](disaster-recovery.md)。

## 4. 安全事故

若懷疑機密外洩（API 金鑰、`DJANGO_SECRET_KEY`、資料庫憑證）：

1. **立即輪換**外洩機密（更新 `.envs/` 並重新部署）。
2. 檢查存取日誌是否有異常存取。
3. 全庫掃描是否有同類問題（grep 機密樣式）。
4. 依 [governance/governance.md](../governance/governance.md) 的安全回應協議記錄與通報。

> 系統設計上 API 回應與日誌**不外露**內部錯誤細節或機密（FR-014），
> 失敗的 `error_detail` 僅存於資料庫且僅 Admin 可見。

## 5. 健康檢查指令速查

```bash
# 服務狀態
docker compose -f docker-compose.production.yml ps
# Redis 連線
docker compose ... exec redis redis-cli ping
# DB 遷移狀態
docker compose ... run --rm django python manage.py showmigrations conversations
# 端到端煙霧測試：送出查詢並輪詢（見 product/user-guide.md §2）
```

## 6. 升級與通報路徑

| SEV | 通報對象 |
|-----|----------|
| SEV-1 / SEV-2 | 後端負責人 + DevOps + 平台 / 安全負責人 |
| SEV-3 | 後端負責人 |
| SEV-4 | 於日常站會 / 事故單追蹤 |

> 對應的負責人角色見 [charter/project-charter.md §5](../charter/project-charter.md)。

## 7. 事後檢討（Postmortem）

SEV-1 / SEV-2 事故須於 5 個工作日內完成無究責式（blameless）Postmortem，內容含：
時間軸、根因、影響範圍、緩解與永久修復、預防行動（並轉為
[backlog](../governance/backlog.md) 待辦或 GitHub Issue）。

## 8. 監控現況與待補

回覆任務指標已交付（#20）：以結構化日誌 seam 發送延遲 / 狀態 / queue 積壓 / 失敗率，
並由 `check_failure_rate` 做失敗率告警（指標清單與建議 beat 排程見
[infrastructure.md §8](infrastructure.md)）。仍待補：分散式追蹤（tracing）與將指標接上正式
後端 / dashboard（@sre），追蹤於 [backlog](../governance/backlog.md) 的可觀測性（OPT-004）項目。
