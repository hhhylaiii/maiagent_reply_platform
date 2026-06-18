# 災難復原文件（Disaster Recovery, DR）

> 本文件定義資料備份、還原與災難情境的復原程序。事故的偵測與處理流程見
> [incident-response.md](incident-response.md)。

---

## 1. 復原目標

| 指標 | 目標 | 說明 |
|------|------|------|
| RPO（可容忍資料遺失） | ≤ 24 小時 | 依每日備份；可透過提高備份頻率收斂 |
| RTO（可容忍中斷時間） | ≤ 2 小時 | 由備份還原 + 服務重啟所需時間 |

> 上述為建議基線值，正式上線前應依業務 SLA 與利害關係人共識調整並納入章程。

## 2. 受保護的資料資產

| 資產 | 儲存 | 重要性 | 備份方式 |
|------|------|--------|----------|
| 應用資料（對話 / 訊息 / 場景 / 使用者） | PostgreSQL | 關鍵 | `pg_dump` 至 `*_postgres_data_backups`（`/backups`） |
| Celery 任務 / 結果 | Redis | 暫時性 | 可重建，不需長期備份（見 §5） |
| 上傳媒體 | `*_django_media` volume | 視內容而定 | volume 快照 / 物件儲存同步 |
| 設定與機密 | `.envs/`（庫外） | 關鍵 | 以安全管道另行保管（密鑰保管庫） |

> 對話以**附加式（append-only）** 訊息模型儲存，且狀態為單次受控寫入，
> 還原後資料一致性風險低（無就地覆寫造成的部分寫入）。

## 3. 備份程序（PostgreSQL）

cookiecutter-django 內建備份腳本（於 postgres 容器內）：

```bash
# 建立一份備份
docker compose -f docker-compose.production.yml exec postgres backup

# 列出現有備份
docker compose -f docker-compose.production.yml exec postgres backups

# 將備份檔複製出容器（離站保存）
docker compose -f docker-compose.production.yml cp \
  postgres:/backups ./postgres-backups
```

**建議排程**：以 cron / 排程器每日觸發 `backup`，並將 `/backups`
同步至離站物件儲存（異地備援）。保留策略建議：每日保留 7 份、每週保留 4 份。

## 4. 還原程序（PostgreSQL）

```bash
# 1. 停止會寫入資料庫的服務（避免還原期間競寫）
docker compose -f docker-compose.production.yml stop django celeryworker celerybeat

# 2. 確認可用備份
docker compose -f docker-compose.production.yml exec postgres backups

# 3. 還原指定備份檔
docker compose -f docker-compose.production.yml exec postgres restore <backup-filename>

# 4. 重啟服務並驗證
docker compose -f docker-compose.production.yml up -d django celeryworker celerybeat
```

**還原後驗證清單**：

- [ ] 可登入 Admin，對話 / 場景筆數與還原點相符
- [ ] 存在 `is_default=True` 的啟用場景
- [ ] 送出一筆測試查詢可正常生成回覆（端到端煙霧測試）
- [ ] Celery worker 連線 Redis 正常（Flower 可見）

## 5. 災難情境與對應

| 情境 | 影響 | 復原動作 |
|------|------|----------|
| PostgreSQL 資料損毀 / 遺失 | 對話 / 場景遺失 | 依 §4 從最近備份還原 |
| Redis 遺失 | 進行中任務遺失 | Redis 為暫時性；**處於 `pending`/`processing` 的對話**需重新派工或由使用者重送（見下） |
| 應用容器毀損 | 服務中斷 | 重建映像 → 重啟（資料在 volume 中不受影響） |
| 整機 / 機房失效 | 全面中斷 | 於替代環境以離站備份 + `.envs` 重建堆疊（RTO 內） |
| 錯誤遷移 / 部署 | 資料或 schema 異常 | 回滾映像；不可逆遷移則由備份還原（見 [deployment.md](deployment.md) §8） |

### Redis 遺失後的 in-flight 任務

由於回覆採非同步生成，Redis 遺失會讓佇列中或執行中的任務消失。對話會停在
`pending` 或 `processing`。復原選項：

1. **使用者重送**：多輪端點會把狀態重置為 `pending` 並重新派工。
2. **營運重派**：撈出非終態對話（`status in (pending, processing)`）以管理指令重新
   `generate_ai_reply.delay(...)`。

> 此為已知缺口；提升韌性（持久化佇列 / 重送機制）追蹤於
> [backlog](../governance/backlog.md) 的可靠度項目。

## 6. 演練（DR Drill）

建議每季執行一次還原演練：取最近備份還原至隔離環境，跑端到端煙霧測試，
量測實際 RTO 並回饋修正本文件目標值。
