# 灰度发布台（grayroll）

**所属领域：应用开发 · 子方向：全栈开发**

全栈产品：功能开关登记 → 环境绑定 → 人群圈选 → 灰度规则 → 发布生效 → 紧急熔断 → 单点覆盖 → 变更历史 → 在线求值。

## 骨架一句话

功能开关按环境配置灰度比例与人群，发布须版本落库才能生效，紧急熔断与变更历史同源。

## H3 切口候选（写路径互斥 · 须择一）

1. **发布生效**：同事务写入正式生效配置并升版本锁旧版，或只写影子发布草案、升正时原子落正式区（正式区升正前零改）。
2. **紧急熔断**：同事务立即写正式关闭并记变更，或影子紧急草案确认后原子熔断。
3. **人群绑定**：同事务写正式人群规则，或影子绑定草案升正。

正确性口径只能走甲乙中的一种且两边不得混用。

## 一键起环境

```bash
docker compose up -d --build
```

浏览器：http://localhost:11720

- `admin` / `admin123`（管理员）
- `writer` / `writer123`（发布员）
- `viewer` / `viewer123`（只读）

## 本地开发

```powershell
cd projects/17-grayroll
$env:PYTHONPATH="backend"
python -m uvicorn app:app --app-dir backend --reload --port 8020
python -m pytest
python scripts/count_loc.py
```

## 空桩

- 远程配置推送（`remote_push`）：已接通。`POST /api/stubs/remote-push/run` 默认 `dry_run=true`，演练正式区零增、拒写备注；仅 `dry_run=false` 实推才写正式备注，同事务落变更历史与审计并跨表联查，成功后当日封盘、同日拒写。
- 实验平台桥接（`experiment_bridge`）：仍为空桩，接口固定返回 501。

### 正确性口径（取甲，不开第三路）

`dry_run=true` 只读预览正式备注（`flags.description`），正式区零增、拒写备注，返回 `wrote_official=false`。
`dry_run=false` 才写正式备注，且正式备注、`change_history`、`audit_log` 三处同事务落库，提交前跨表联查账实；任一不符即整笔回滚。
不采用「演练只落影子备注草案」的乙路径，避免与正式区混用。

### 争用与取舍（分写）

- 争用：同开关同日共用「远程推送演练互斥」锁键 `remote-push-rehearsal:{flag_id}:{day}`。用单条 `INSERT ... ON CONFLICT DO UPDATE ... WHERE expires_at<=now` 原子抢占，避免先查后写导致双成；败方落 `contention_marks` 痕迹并返回 409，零正式改。
- 取舍：实推成功即写入当日封盘键 `remote-push-seal:{flag_id}:{day}`，到期为次日零点；当日再实推一律 409 拒写，演练（只读）不受封盘影响。锁与封盘都按自然日分键，跨日自动放开，不做人工解封。
