# 工单 · 「崩溃与留证」卡片（交给 WorkBuddy）

> 写于 2026-12-04。后端接口已就绪并**已实测**（下面样例是真响应），前端只需要按契约接上去。
> 契约出处：[`web/前端约定.md`](../web/前端约定.md) 第四节新增小节。**两边冲突时以那份为准。**

---

## 0. 背景（一句话）

今天后端加了两件事：**遥测每帧自动落盘**（`live/`）和**每次复位自动切出复位前 12 秒**（`crash/`）。
但界面上完全看不见，主人无法确认"到底有没有录下来"。这张卡片就是把它们显示出来。

价值：答辩/演示时可以直接说「这是一次真实复位的留证，点这里能下载它」，比讲算法有说服力。

---

## 1. 只许改这里

- ✅ `web/index.html`（以及你新增的独立 JS/CSS 块）
- ❌ **不许碰** `app.py`、`tools/`、固件、`db`/`data_analysis`
- ❌ 不许自己新增接口；不够用就提出来，**由我加**

## 2. 三个只读接口（已实测可用）

```
GET /api/crashes?limit=20
→ {"count":1,"keep":20,"dir":"...",
   "items":[{"file":"crash_20261204_120000.csv","meta_file":"crash_20261204_120000.json",
             "time":"2026-12-04 12:00:00","reason":"INT_WDT","prev_uptime":100,
             "new_uptime":2,"rows":24,"window_s":12,"size_kb":8.2,"has_csv":true}]}

GET /api/crashes/crash_20261204_120000.csv      → 文件下载（Content-Disposition: attachment）
GET /api/crashes/crash_20261204_120000.json     → 同上（.json 也行）

GET /api/storage
→ {"live":{"enabled":true,"path":"...\\live\\live_20261204_121120.csv","rows":1234,
           "size_kb":96.1,"keep":6,"max_mb":4.0,"errors":0},
   "crashes":{"count":1,"keep":20,"dir":"..."},
   "raw_dir":"..."}
```

**空状态就是 `count: 0` + `items: []`** —— 不是错误，不要弹错。
**`errors > 0`** = 落盘写过失败次数（不影响采样），显示成提示即可。

## 3. 界面要求

### 3.1 五行

| 行 | 内容 | 数据 |
|---|---|---|
| 1 | 本次在线时长 `3 分 12 秒` | `snapshot.uptime`（`/api/snapshot`） |
| 2 | 落盘状态 `写中 · 1234 行 · 96.1 KB`；`errors>0` 加红字「写入异常 N 次」 | `/api/storage.live` |
| 3 | 最近一次复位：`12-04 12:00:00` + 原因徽标；无则「本次运行以来没复位过」 | `crashes.items[0]` |
| 4 | `已留证 1 份 · 保留最近 20 份` | `crashes.count` / `keep` |
| 5 | 折叠列表（默认收起）最近 5 次：`时间 │ 徽标 │ 24 帧 │ 下载 CSV │ 下载 JSON` | `crashes.items` |

### 3.2 原因徽标（**必须区分**）

| `reason` | 含义 | 样式 |
|---|---|---|
| `USB` / `POWERON` | 人为/工具导致（重启后端就会来一条） | 灰 |
| `BROWNOUT` | 供电问题 | 红 |
| `TASK_WDT` / `INT_WDT` / `PANIC` | 固件崩溃 | 橙 |
| 其它/空 | 未知 | 灰 |

> 为什么强调：把所有复位都标红，会把"我重启了一次后端"误读成"设备不稳定"。

## 4. 验收（缺一条不算完成）

1. `count=0` 时显示空状态「还没有复位记录（这是好事）」，不报错、不白屏
2. 后端完全挂掉时，这块显示「状态未知」，**页面其他部分照常可用**
3. 点「下载 CSV」真的能拿到文件（`crash_*.csv`）
4. 徽标颜色只用于**文字或边框**，**不许给卡片铺底色**
5. 不新增 `alert / confirm / prompt`
6. 不破坏现有 9 处补丁（见前端约定第三节）

## 5. 交付方式

1. 只交 `web/index.html` 的 diff（或整文件），说明插入位置（建议：语音唤醒卡片下方，独立一块）
2. 附一句"我验过什么"：空状态 / 有数据 / 后端挂掉三种情况各自的截图或描述
3. 我会用 `python tools/check.py`（9/9）和真机跑一遍复核，**不通过不合并**

---

## 附：本地怎么造一条假留证来调试

```powershell
# 落到 data_analysis\raw\crash\ 下（文件名必须符合 crash_YYYYMMDD_HHMMSS.csv/.json）
$d = 'C:\Users\Ayan\Desktop\大肥鱼\data_analysis\raw\crash'
[System.IO.File]::WriteAllText("$d\crash_20261204_120000.csv",
  "time_iso,ts`n2026-12-04 12:00:00,1796350000.0", (New-Object System.Text.UTF8Encoding($false)))
[System.IO.File]::WriteAllText("$d\crash_20261204_120000.json",
  '{"time":"2026-12-04 12:00:00","reason":"INT_WDT","prev_uptime":100,"new_uptime":2,"rows":1,"window_s":12}',
  (New-Object System.Text.UTF8Encoding($false)))
```

调试完记得删掉这两个文件（它们会被 `/api/crashes` 当成真记录展示）。
