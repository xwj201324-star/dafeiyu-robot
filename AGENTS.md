# 本机工作约定（必须遵守）

## 〇、开工先读这两份（2026-12-05 加，优先于本文其余部分）

1. **`协同协议.md`** —— 多窗口/多 Agent 的域分工、开工令模板、三行回执、冲突裁决
2. **`工程规范.md` 三b** —— 谁能改哪些文件、禁止清单 5 条

规矩都在文件里，不要在记忆里找；文件没有的就问主人，不要猜。

## 一、磁盘铁律
**所有会产生大文件 / 占空间的操作，一律走 D 盘，禁止写 C 盘。**

具体：

| 类型 | 落盘位置 |
|---|---|
| 工作目录、临时文件、中间产物 | `D:\Aurabot\work\` |
| RVC / 训练环境、缓存、数据集、模型 | `D:\Aurabot\rvc\` |
| uv / pip / npm 缓存 | `D:\Aurabot\rvc\uv-cache`（设 `UV_CACHE_DIR`） |
| 音视频抽取、分离、切片 | `D:\Aurabot\rvc\dataset\` |
| 下载的大型安装包 | `D:\Aurabot\work\downloads\` |

C 盘只允许放：代码/配置这类**几 MB 的文本文件**（比如本工作区里的脚本和小配置）。
C 盘空间紧张（2026-11-04 时仅剩 13GB），页面文件占 15GB，不要再往 C 写任何大的东西。

### 已迁移到 D 盘的大目录（2026-11-15，用 Junction 链接）

`~/.dsh/plugins-data/aurabot/` 下这三个目录已经**实体搬到 D 盘**，原位置留的是目录链接（Junction），
代码照常访问原路径即可，**不要删链接、不要往原路径写实体文件**：

| 原路径（链接） | 实际位置 | 内容 |
|---|---|---|
| `~/.dsh/plugins-data/aurabot/songs/` | `D:\Aurabot\data\aurabot\songs\` | 翻唱分离的 wav 中间产物 |
| `~/.dsh/plugins-data/aurabot/backups/` | `D:\Aurabot\data\aurabot\backups\` | 自动备份 zip |
| `~/.dsh/plugins-data/aurabot/douyin/` | `D:\Aurabot\data\aurabot\douyin\` | 抖音浏览器缓存 |

以后**新建**的大目录一律直接建在 `D:\Aurabot\data\` 下，不要再落到 C 盘。


## 二、当前部署事实（排查用）
- DSH Web GUI 端口每次重启都会变，用运行时上下文里的 URL，别硬编码。
- Aurabot 插件：`~/.dsh/plugins-data/aurabot/`
  - 自写模块：`modules/`（`discipline` 规矩、`tts-api` 语音接口、`persona-switch` 人格切换、`voice` 替换版）
  - 人格：`personas/dafeiyu.md`（默认）、`personas/ay.md`（AY/恋人）
  - 语音样本：`modules-data/tts-api/voices/`
- TTS：小米 MiMo `https://api.xiaomimimo.com/v1`，模型 `mimo-v2.5-tts-voiceclone`（限时免费）
- ESP32 本地 ASR：`D:\Aurabot\work\esp32\asr_server.py`，venv `asr-venv`，端口 8767，开机自启走 `autostart-asr.ps1`
  - faster-whisper large-v3，常驻约 2.8GB，是翻唱撞 `_ArrayMemoryError` 的主因；已加 `POST /unload` 和空闲 10 分钟自动卸载（`ASR_IDLE_SEC`），但实测卸载只还显存、物理内存几乎不还，真紧张时只能停进程
  - 任务管理器里它是「父进程 4MB + 子进程 2.8GB」两个 python，**那 4MB 的不是僵尸，杀父进程会把服务一起带走**（2026-12-04 踩过）
- 翻唱/RVC：`D:\Aurabot\rvc`，环境 `env\`，Applio `Applio\`，分离模型 `separator-models\`
- 训练注意：RTX 5060 是 sm_120，训练前必须设 `TORCH_CUDA_ARCH_LIST=12.0`，否则 ptxas 会因编译内核吃爆内存。

## 三、机器情况
- GPU：RTX 5060 Laptop 8GB
- 可用内存经常只有 6GB 左右 → 训练用 `--batch-size 2`，不要开 checkpointing
- ffmpeg（插件版）：`D:\Aurabot\rvc\bin\ffmpeg.exe`
- 系统 Python：`C:\Users\Ayan\AppData\Local\Programs\Python\Python314\python.exe`

## 四、干活效率守则（省 token，必须遵守）

0. **只做被明确要求的事**（2026-12-04 用户明确要求）：不许擅自扩大范围——不主动停、杀、改用户正在跑的服务、进程、脚本。发现别的东西占资源，**先报告再问**，不许自己动手清理。ESP32 小车那套（`asr_server.py` / `venv-monitor` / 串口 / 8767 / 8000）**很重要**，没有明确指示一律不许碰。
用户对成本敏感，这里每条都是硬要求：

1. **少读整段**：日志/文件只取需要的几行（`Select-String -Pattern` 命中行、`-Tail 5`），禁止整文件 dump、禁止全目录递归扫描后打印。
2. **一条命令多做事**：改完就顺手验证，别拆成「改 → 部署 → 检查 → 再检查」四轮。
3. **不重复摸索**：同一个文件/接口/路径查过一次，把结论写进本文件，后续直接用，不再现场探查。
4. **改代码前先想清**：能一次改对的就别试错。改模块必须：先 `--check` 语法，再部署，部署后只验一次关键点。
5. **回答简短**：用户问什么答什么，不铺垫、不复述、不重复贴大表格。
6. **长任务开新会话**：同一个话题超过 ~40 轮后，新话题另开新会话（历史上下文每轮都要重算，是最大开销）。
7. **大改先确认**：涉及重写模块/重跑训练这类大动作，先用一两句话确认，别直接开干再返工。

## 五、当前功能地图（省得以后现场查）
- 人格隔离：`modules/persona-scope`（别人永远 dafeiyu 人格 + Candies 音色；AY 只对主人）
- 人格切换：`modules/persona-switch`（`/切人格 ay|默认`，同时切 TTS 样本）
- 规矩：`modules/discipline`（休眠/10条上限/续聊/约聊窗口/语音请示/自动汇报/每轮注入 13 条规矩）
- 语音：`modules/voice`（替换版，只用 tts-api，失败降级文字）
- TTS：`modules/tts-api`（MiMo 克隆；样本 `阿yan`=AY、`Candies`=大肥鱼；tts_say 有防念歌词硬拦）
- 翻唱：`modules/song`（替换版；工具 `qq_song_cover(song,pitch,who)`；唱歌只发 mp3 文件；优先女声源、不变调；音源黑名单排除伴奏/纯音乐）
- 轻记忆：`modules/memory-lite`（SQLite+FTS5 召回，库在 `D:\Aurabot\memory-net\lite.db`；三档记忆：硬记 `pinned`（交代过的规矩/身份 → importance≥0.9 永不忘）/ 普通（会淡）/ 流水 `importance=0` 不注入；每轮注入 = 常驻块（小档案/经验/说话方式，≤320 字，**按会话去重**：内容变/隔 20 分钟/满 12 轮才重注入）+ 相关前 6 条，去重生效后单轮约 280 字 / ~200 token；淡忘规则：普通条目 30 天没被想起 ×0.72，<0.15 归零（原文留库）；命中 5 次以上每次 +0.04 巩固；每天 04:00/16:00 自动维护（提炼走内置 `consolidate` → 同步索引 → 合并近乎重复 → 淡忘）；**情绪加权** `salience`：文本情绪词+标点算 0~1，`importance +0.2×sal`、淡忘因子 0.72→最高 0.92、检索 +0.3×sal（`mood.json` 的心情只作 ≤0.18 小加成，避免全库变粘）；**内置 memory 注入已关** `config.memory.enabled=false`，数据 `memories.json` 保留未删）
- 关键接口：`/api/modules`、`/api/song/status|search|request|pitch`、`/api/ext/tts-api/config`、`/api/ext/discipline/rule-preview`、`/api/ext/persona-scope/scope/check?uid=&apply=1`、`/api/ext/memory-lite/status|search?q=&scope=|migrate|builtin?q=off|settings|sync|merge|decay|maintain`
- Node/SQLite 事实：宿主是 Electron 44.7.0 / Node 24.21.0，**`node:sqlite`(DatabaseSync) + FTS5 可用**；FTS5 的 unicode61 切不开中文，用「单字分词 + 2~3 字滑窗短语查询」绕过
- 改面板不认的配置：`POST /api/ext/discipline/admin/patch`（例如 `{"song":{"keepWork":true}}`）

