# CampusAI 校园达人 🎓

<div align="center">

**校园活动时间线** · 自动记录 Windows 与 Android 活动，补记上课、运动和睡眠，按去重时间回顾课程投入。

[![Python](https://img.shields.io/badge/Python-3.12%20%7C%203.13-3776AB?logo=python&logoColor=white)]()
[![Flask](https://img.shields.io/badge/Flask-3.1-000?logo=flask&logoColor=white)]()
[![SQLite](https://img.shields.io/badge/SQLite-WAL%20mode-003B57?logo=sqlite&logoColor=white)]()
[![License: MIT](https://img.shields.io/badge/License-MIT-green)](LICENSE)
[![PRs Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen)](CONTRIBUTING.md)
[![GitHub last commit](https://img.shields.io/github/last-commit/liburce0412-alt/322creating-big-program)]()
[![Code size](https://img.shields.io/github/languages/code-size/liburce0412-alt/322creating-big-program)]()

</div>

---

[开题报告 PPTX](docs/presentations/CampusAI-开题报告.pptx) · [演示答辩 PPTX](docs/presentations/CampusAI-演示答辩.pptx) · [同步服务健康检查](https://campusai.campus3ai.xyz/pearl/api/health)

## 📋 目录

- [项目简介](#项目简介)
- [功能特性](#功能特性)
- [技术栈](#技术栈)
- [系统架构](#系统架构)
- [快速开始](#快速开始)
- [API 文档](#api-文档)
- [数据库设计](#数据库设计)
- [C 课程代码](#c-课程代码)
- [前端设计系统](#前端设计系统)
- [开发指南](#开发指南)
- [部署指南](#部署指南)
- [测试](#测试)
- [贡献](#贡献)
- [许可证](#许可证)

---

## 项目简介

CampusAI 校园达人是面向小组的独立活动记录工具。在 Android 或 Windows 客户端登录后，可以开始和暂停本机记录，也可以查看两端合并的时间线、项目周报、年度热力图和成就，或打开 AI 对话。带起止时间的补记和设备活动共用时间线。仅记时长的旧手记和番茄钟保留各自的统计。

### 先开始记录

1. 在客户端注册，另一端用同一账号登录。新安装默认连接 `https://campusai.campus3ai.xyz/pearl`，已经设置过的客户端会沿用原服务地址。需要切换服务时先同步待传记录，再退出重登。
2. 每台设备分别点「开始记录」。手机按提示授予使用情况访问，按需选择可读取标题的应用。电脑锁屏、休眠和持续闲置时停止累计。
3. 回到「时间线」，点「＋ 补记」选择日期和时段，也可以点轨道空白处或两段活动之间的「＋ 补记」自动带入时间。跨夜时把结束日期选为次日。补记与修正都需要联网保存。
4. 点开补记可以编辑或删除。选中自动记录后，点「修正记录」改这段的标题和项目，点「撤销修正」可恢复自动归属。同一手机应用连续切换页面时，只有技术名称的片段会折叠，展开后仍可逐段查看和修正。
5. 打开「项目」按用途或项目查看用时，点一行可展开对应时段。在「待归类」中选择应用，可设「应用默认」、选择「按标题」或「只改一段」。例如把学习通默认归为「课程学习」，把标题包含「操作系统」的记录细分到这门课。只有应用名时，客户端会建议用途，具体课程由你确认。
6. 在「归类规则」中修改或撤回规则，同一平台、同一应用的历史与后续记录都会按新规则归类。单段修正优先，其次为最长的标题关键词、采集时已有的项目和应用默认值。「设备」可筛选应用，「周报」可回看每天的项目明细，年度热力图可打开当天时间线。
6. 想用 AI 时，在「AI 洞察」的模型设置里填写个人密钥。当前线上服务没有共享模型密钥，自动日报保持关闭。个人请求会经同步服务发送到所选模型，可能包括应用名、标题和手工补记摘要。

自动采集记录设备活动时段，不能直接衡量专注程度。Android 的后台周期由系统安排，回到客户端会主动补采。两端按事件标识重试。时间线、项目周报与热力图按北京时间零点分日，对设备与手工时段取并集。比如设备已记录 70 分钟，补记 30 分钟，其中 10 分钟重叠，当天共计 90 分钟。

---

## 功能特性

### 📝 混合记录

- 在时间线随手补记，自定义类别、描述、项目或课程。点击「全天」展开 24 小时轨道，点「聚焦」回到有活动的时段。
- 「更多 → 手工记录」可按类别筛选，或搜索描述、类别和项目。点一条仅记时长的旧记录，勾选填写起止时间即可加入时间线。编辑保留原登记时间。
- 「手工统计」按条目累计时长，包含没有起止时间的记录。跨日补记按自然日分摊。需要查看去重用时时以时间线为准。

### 🍅 番茄钟

内置番茄工作法计时器，支持多种专注时长。

- **三种模式** — 25 分钟（短专注）、50 分钟（标准）、90 分钟（深度）
- **连击追踪** — 自动计算连续打卡天数
- **经验系统** — 每次完成获得 50 经验值，升级解锁新功能
- **日/周统计** — 今日专注时长、本周趋势、总览

### 🏆 成就系统

Caesar 的 16 枚徽章沿用「第一束光」「初见山峰」「稳定节奏」等名称和几何外框，并使用客户端统一的暖色。带起止时间的补记和设备活动取并集，记录器分批上传的同一段活动只计一次。专注类成就读已完成的番茄钟，手记类成就读实际填写的备注。年度热力图按北京时间零点分日，选中日期可打开当天时间线。

原有账号勋章仍按下表解锁。

| 徽章 | 触发条件 |
|------|---------|
| 🍅 初次专注 | 完成第一次番茄钟 |
| ⏰ 专注达人 | 累计 10 次番茄钟 |
| 🔥 专注大师 | 累计 50 次番茄钟 |
| 📝 初次记录 | 添加第一条时间记录 |
| 📊 时间管理者 | 累计 10 条时间记录 |
| ⭐ 见习达人 | 达到等级 5 |
| 🌟 校园达人 | 达到等级 10 |
| 🤖 AI 初体验 | 首次生成 AI 报告 |
| 📅 连续三天 | 连续 3 天使用番茄钟 |
| 🏆 一周全勤 | 连续 7 天使用番茄钟 |

### 🤖 AI 智能分析

玻璃球使用 Caesar 的光谱着色器、场景背景和对话布局。模型接收当前账号的设备活动、补记、修正后的归属和去重汇总。仅记时长的手记按登记日作为补充，不推算起止时间。

- **模型选择** — DeepSeek 或 Gemini。
- **历史与对话** — 模型实际返回内容后，按账号保存报告或完整一轮对话。已标记为演示的旧报告从历史列表中排除。
- **模型配置** — 支持服务器环境变量和客户端模型设置中的个人密钥。手动请求使用当前所选供应商。缺少密钥、超时和上游拒绝会显示各自的状态。

### 原有数据结构练习

原项目的数据结构练习位于 `c_lib/`。两个客户端通过 Flask 和 SQLite 读写活动。

| 模块 | 用途 | 算法 |
|------|------|------|
| hash_table | 用户/记录快速查询 | 哈希表 |
| linked_list | 独立链表操作 | 双向链表 |
| queue | 独立队列操作 | FIFO 队列 |
| stack | 独立栈操作 | LIFO 栈 |
| kmp | 独立字符串匹配操作 | KMP 算法 |
| binary_search | 按时间排序 | 二分查找 |

命令行分发入口目前接入了 `queue`，其余练习保留源码。

### 响应式界面

- 两端共用暖白珠光底图、石墨文字、珊瑚色主按钮和录制状态。手机顶部可直接打开 AI，「更多」可以进入成就和记录设置。
- Glisse 提供时间线的日期控件、视图切换和详情面板。桌面左侧看活动、右侧编辑，手机点开活动从底部展开详情与表单。
- AI 玻璃球沿用 Caesar 的黑银镜面、折射和动态波纹，球芯高光随波纹呈现珊瑚色和香槟色。年度热力图的日期可以直接打开当天的活动。

---

## 技术栈

### 后端

| 技术 | 版本 | 用途 |
|------|------|------|
| Python | 3.12（部署）与 3.13（本地） | 主语言 |
| Flask | 3.1.3 | Web 框架 |
| Gunicorn | 27.0.1 | WSGI 服务器 |
| SQLite | 3.x | 数据库（WAL 模式） |
| PyJWT | 2.x | JWT 认证 |
| requests | 2.x | AI API 调用 |

### 前端

| 技术 | 说明 |
|------|------|
| 原生 HTML5 | 语义化标签 |
| CSS3 | 自定义属性（变量）、Grid/Flexbox、毛玻璃 |
| Vanilla JS | 通过消息桥调用原生网络和采集操作 |
| Android WebView / Windows WebView2 | 从安装包加载界面，系统层负责授权和活动采集 |
| React 与 Glisse | 时间线与详情控件，构建产物随仓库提供 |
| WebGL | Caesar 光谱玻璃球 |

### 基础设施

| 组件 | 说明 |
|------|------|
| Nginx | 可选的 API 反向代理 |
| C (campus_lib) | 独立课程练习 |
| SQLite WAL | Write-Ahead Logging 支持并发读写 |

---

## 系统架构

```text
Android 客户端（WebView + 系统使用记录 / 无障碍标题） ─┐
                                                    ├─ /api/ → Flask → SQLite
Windows 客户端（WebView2 + 前台窗口 / 控件标题）    ─┘            └→ AI 供应商
```

客户端从安装包加载同一套界面。原生层持有当前账号的登录凭据，负责记录状态、离线队列和 API 请求。两个设备用同一账号登录即可在任一端查看合并后的活动。Flask 提供数据和 AI 接口，界面随客户端更新。

### 请求/响应规范

- 认证: `Authorization: Bearer <token>`。原生客户端使用可单独撤销的设备会话，连续闲置 30 天过期。兼容 API 的 JWT 有效期为 72 小时。
- 请求体: `Content-Type: application/json`
- 响应格式: `{"key": value, ...}`
- 错误格式: `{"error": "描述信息"}`
- HTTP 状态码: 200(成功) / 201(创建) / 400(参数错误) / 401(未登录) / 404(不存在) / 409(冲突) / 500(服务器错误)

---

## 快速开始

使用线上同步服务时只需[打开客户端](#5-打开客户端)。以下安装步骤供自行运行后端的开发者使用。Windows 可直接在仓库根目录双击 `run.bat` 启动本地服务，首次启动会准备 Python 环境和依赖。

### 环境要求

- Python 3.10 及以上，已验证 3.13
- pip
- gcc / make（可选，编译 C 模块）
- Nginx（可选，生产部署）

### 1. 克隆仓库

```bash
git clone https://github.com/liburce0412-alt/322creating-big-program.git
cd 322creating-big-program
```

### 2. 安装依赖

```bash
cd backend
pip install -r requirements.txt
```

`requirements.txt` 包含:
```
flask          — Web 框架
pyjwt          — JWT 令牌
requests       — AI API HTTP 调用
gunicorn       — WSGI 服务器 (生产环境)
```

### 3. 启动开发服务器

```bash
python app.py
```

Windows 本机客户端可填 `http://127.0.0.1:5000`。手机与服务电脑处在同一局域网时填电脑的内网地址，例如 `http://192.168.1.10:5000`。公网服务使用 HTTPS。`/api/health` 用于验证服务连通性。

配置了 `CAMPUS_SECRET` 的部署沿用原签名。其他实例首次启动会在自己的 SQLite 数据库里生成签名密钥，曾依赖旧源码默认签名的账号升级时需要重新登录。

### 4. 编译 C 模块（可选）

```bash
cd ../c_lib
make clean && make
```

这里构建的是独立的课程练习。运行活动记录服务只需安装后端依赖。

### 5. 打开客户端

- **Windows** 运行 `pwsh -File collectors/windows/build.ps1 -Package`，解压 `collectors/windows/build/CampusAI-Windows-x64.zip` 并运行其中的 `CampusAI.exe`。升级时先从托盘退出旧版，再在新目录中解压运行。客户端使用系统的 Microsoft Edge WebView2 Runtime。首页「开始记录」采集前台应用和窗口标题。关闭窗口可收至托盘，在「更多 → 记录设置」可指定读取文档或选中标签标题的进程。锁屏、休眠间隔和连续闲置 3 分钟后会停止累计。
- **Android** 安装 `CampusAI-debug.apk`，在应用内登录同一账号，点「开始记录」并按系统提示允许使用情况访问。要读取可见标题，在「更多 → 记录设置」选择应用并开启无障碍服务。[Android 构建与权限设置](collectors/android/README.md)
- **查看与分析** 在任一端点开时间线中的片段，可查看标题、设备、时段和重叠用时。把标题中的固定文字关联到项目或课程后，历史和后续匹配记录会一起归类。「周报」可以按项目查看每天的明细，「AI 洞察」可以对话或查看报告。

两个记录器都保存尚未确认的上传内容。服务器以账号、设备、事件 ID 识别重传。时间线和统计排除 Android 未识别前台应用的亮屏占位及已识别的系统桌面，保留原始事件、手工补记和已修正的活动。设备和补记的时段去重后计入热力图。设备用时和应用排行只统计自动记录。不同项目同时进行的时间单列为「多项目并行」。尚未指定项目时，客户端按用途展示分布，可在「待归类」中继续整理。

### 6. 配置 AI 分析

服务器可设 `DEEPSEEK_API_KEY` 或 `GEMINI_API_KEY`。个人密钥在 AI 页的模型设置中填写。模型未配置时仍可查看时间线、项目用时、热力图和成就进度。

在 AI 模型设置开启「自动日报」后，从开启当天起，服务会把已经结束且有活动的北京时间自然日交给所选模型。日报使用服务端密钥。迟到的活动、补记与修正可触发受影响日期的报告更新，失败详情可在设置中查看并重试。`run.bat` 或 `python backend/app.py` 会启动日报任务。使用 Gunicorn 时另外运行 `python backend/daily_reports.py`，单次处理可加 `--once`。

默认模型是 `deepseek-flash` 和 `gemini-3.5-flash`，可分别通过 `DEEPSEEK_MODEL` 和 `GEMINI_MODEL` 指定同一供应商支持的模型。[DeepSeek 模型目录](https://api-docs.deepseek.com/quick_start/pricing/) · [Gemini 模型说明](https://ai.google.dev/gemini-api/docs/models/gemini-3.5-flash)

---

## API 文档

### 认证相关

#### 注册

```http
POST /api/register
Content-Type: application/json

{"username": "zhangsan", "password": "123456"}
```

响应 `201`:
```json
{
  "token": "eyJhbGciOiJIUzI1NiIs...",
  "user": {"id": 1, "username": "zhangsan", "level": 1, "exp": 0}
}
```

#### 登录

```http
POST /api/login
Content-Type: application/json

{"username": "zhangsan", "password": "123456"}
```

响应 `200`:
```json
{
  "token": "eyJhbGciOiJIUzI1NiIs...",
  "user": {"id": 1, "username": "zhangsan", "level": 3, "exp": 120}
}
```

#### 原生会话与退出

在注册或登录请求体附加 `"client_session": true`，返回的 `token` 当作不透明字符串使用。每台设备有独立会话，服务端只存令牌摘要。`POST /api/logout` 携带该设备的 Bearer 会话即可撤销当前会话，其他设备继续同步。离线退出先清除本机凭据，服务端会话在闲置期满前可能仍有效。

### 用户

#### 获取用户信息

```http
GET /api/user/profile
Authorization: Bearer <token>
```

响应 `200`:
```json
{
  "user_id": 1,
  "username": "zhangsan",
  "level": 3,
  "exp": 150,
  "exp_needed": 300,
  "exp_percent": 50.0,
  "today_focus_min": 75,
  "total_pomodoros": 12,
  "total_records": 25,
  "total_achievements": 3,
  "streak_days": 5,
  "created_at": "2026-07-03 14:00:00"
}
```

#### 获取成就列表

```http
GET /api/user/achievements
Authorization: Bearer <token>
```

### 时间记录

#### 新增记录

带时段的补记提交整分钟 Unix 毫秒，结束时间不得晚于当前时间。服务端由起止计算分钟数。仅记时长时，省略 `start_ms` 和 `end_ms`，改传正整数 `duration_min`。

```http
POST /api/time-records
Authorization: Bearer <token>
Content-Type: application/json

{"category":"上课","description":"课堂讨论","project":"数据结构","start_ms":1775005800000,"end_ms":1775007600000}
```

#### 获取记录列表

```http
GET /api/time-records?page=1&limit=20&category=学习
Authorization: Bearer <token>
```

#### 编辑记录（保留 created_at）

调整时段时同时传入 `start_ms` 和 `end_ms`。未提交起止时间时，已定时段保持不变。下例编辑一条仅记时长的手记。

```http
PUT /api/time-records/1
Authorization: Bearer <token>
Content-Type: application/json

{"category": "运动", "description": "跑步 5 公里", "duration_min": 40}
```

#### 删除记录

```http
DELETE /api/time-records/1
Authorization: Bearer <token>
```

#### 设备采集与混合时间线

采集器使用登录返回的 Bearer token。起止时间为 UTC Unix 毫秒，区间包含起点、不含终点。

```http
POST /api/activity/events
Authorization: Bearer <token>
Content-Type: application/json

{"events":[{"id":"s-041","device_id":"laptop-01","platform":"windows","app":"Code","title":"main.py - 课设 - Visual Studio Code","project":"课设","start_ms":1775005800000,"end_ms":1775005860000}]}
```

返回 `accepted` 和 `duplicates`。整个批次校验后写入，已存在的事件 ID 携带冲突内容时返回 409。

| 接口 | 用途 |
| --- | --- |
| `GET /api/activity/day?date=YYYY-MM-DD` | 按开始时间排列的活动、重叠时间、设备、项目及应用用时 |
| `GET /api/activity/day?date=YYYY-MM-DD&include=project_timeline` | 按项目归属拆分并去重的活动区间及来源 |
| `GET /api/activity/week?date=YYYY-MM-DD` | 周一至周日的逐日用时、每日项目明细、设备及应用统计 |
| `GET /api/activity/heatmap?end=YYYY-MM-DD&days=91` | 连续 1 至 366 个北京时间自然日的去重用时 |
| `POST /api/activity/corrections` | 提交 `device_id`、所选片段的 `event_ids`、`title` 和 `project`。用 `reset: true` 代替标题和项目可撤销，保留原始采集数据 |
| `GET /api/activity/rules` | 当前账号的归类规则与最多 50 个项目或课程候选名 |
| `POST /api/activity/rules` | 提交 `platform`、`app` 和 `project`。默认 `scope: "title"` 需提供标题关键词 `contains`，设置 `scope: "app"` 时省略关键词以指定应用默认归属 |
| `DELETE /api/activity/rules/<id>` | 取消当前账号的规则 |

日、周及周内分日均满足 `total_ms = auto_ms + manual_ms - manual_overlap_ms`。前两项来源时长各自先去重，`overlap_ms` 单独表示设备间并行时间。时间线中的补记使用 `platform: "manual"`，跨日编辑取 `record_start_ms` 和 `record_end_ms`，日内展示取裁剪后的 `start_ms` 和 `end_ms`。

日和周响应的 `by_app` 按用时降序列出 `app` 和 `total_ms`。同名应用的时间取并集，不同应用可能并行，因此不要把各行相加作为总时长。

#### 获取统计

```http
GET /api/time-records/stats
Authorization: Bearer <token>
```

### 番茄钟

#### 完成一次番茄钟

```http
POST /api/pomodoro/complete
Authorization: Bearer <token>
Content-Type: application/json

{"duration_min": 25}
```

#### 番茄钟统计

```http
GET /api/pomodoro/stats
Authorization: Bearer <token>
```

#### 番茄钟历史

```http
GET /api/pomodoro/history?page=1&limit=20
Authorization: Bearer <token>
```

### AI 功能

#### 获取可用模型

```http
GET /api/ai/models
Authorization: Bearer <token>
```

#### 生成 AI 报告

```http
POST /api/ai/report
Authorization: Bearer <token>
Content-Type: application/json

{"model":"deepseek"}
```

报告和对话的 POST 请求可附带 `api_key`。旧版 `GET /api/ai/report?model=deepseek` 使用服务端配置。缺少模型密钥返回 503，上游错误返回 502，超时返回 504。

#### 获取历史报告

```http
GET /api/ai/reports
Authorization: Bearer <token>
```

#### AI 对话

```http
POST /api/ai/chat
Authorization: Bearer <token>
Content-Type: application/json

{"model":"gemini","message":"昨天的数据结构课设实际用了多久？"}
```

### 搜索

#### 关键词搜索

```http
GET /api/search?q=高等数学
Authorization: Bearer <token>
```

### 系统

#### 健康检查

```http
GET /api/health
```

响应 `200`:
```json
{"status": "ok", "message": "CampusAI API is running"}
```

---

## 数据库设计

### ER 概览

```
users (1) ──< time_records (N)
users (1) ──< activity_intervals (N) ── activity_corrections (0 或 1)
users (1) ──< activity_rules (N)
users (1) ──< pomodoro_sessions (N)
users (1) ──< achievements (N)
users (1) ──< chat_history (N)
users (1) ──< ai_reports (N)
```

### 表结构

#### users

| 字段 | 类型 | 说明 |
|------|------|------|
| id | INTEGER PK | 用户 ID |
| username | TEXT UNIQUE | 用户名 |
| password_hash | TEXT | scrypt 加盐哈希，旧 SHA-256 密码在验证成功后迁移 |
| level | INTEGER DEFAULT 1 | 等级 |
| exp | INTEGER DEFAULT 0 | 经验值 |
| created_at | TIMESTAMP | 注册时间 |

#### time_records

| 字段 | 类型 | 说明 |
|------|------|------|
| id | INTEGER PK | 记录 ID |
| user_id | INTEGER FK | 用户 |
| category | TEXT | 分类 |
| description | TEXT | 描述 |
| project | TEXT | 项目或课程 |
| start_ms / end_ms | INTEGER | 补记起止毫秒，只有时长时均为空 |
| duration_min | INTEGER | 时长（分钟） |
| created_at | TIMESTAMP | 创建时间 |

索引: `(user_id)`, `(user_id, category)`, `(user_id, created_at)`

#### pomodoro_sessions

| 字段 | 类型 | 说明 |
|------|------|------|
| id | INTEGER PK | 会话 ID |
| user_id | INTEGER FK | 用户 |
| duration_min | INTEGER | 时长 |
| exp_gained | INTEGER | 获得经验 |
| completed_at | TIMESTAMP | 完成时间 |

#### achievements

| 字段 | 类型 | 说明 |
|------|------|------|
| id | INTEGER PK | 记录 ID |
| user_id | INTEGER FK | 用户 |
| badge_id | TEXT | 徽章 ID |
| unlocked_at | TIMESTAMP | 解锁时间 |

唯一约束: `(user_id, badge_id)`

#### chat_history

| 字段 | 类型 | 说明 |
|------|------|------|
| id | INTEGER PK | 消息 ID |
| user_id | INTEGER FK | 用户 |
| role | TEXT | user / assistant |
| content | TEXT | 消息内容 |
| created_at | TIMESTAMP | 发送时间 |

#### ai_reports

| 字段 | 类型 | 说明 |
|------|------|------|
| id | INTEGER PK | 报告 ID |
| user_id | INTEGER FK | 用户 |
| report_content | TEXT | 报告内容（Markdown） |
| model | TEXT | 生成模型 |
| created_at | TIMESTAMP | 生成时间 |

---

## C 课程代码

`c_lib/main.c` 按命令行参数选择模块，从标准输入读 JSON。已接入的队列练习可从 `campus_lib queue` 运行。

### 编译

```bash
cd c_lib
make clean && make
```

`Makefile` 编译所有 `.c` 文件并链接为单个可执行文件 `campus_lib`。

---

## 前端设计系统

共享样式和导航分别位于 `frontend/css/pearl-system.css` 和 `frontend/js/pearl-nav.js`。登录、手工记录、番茄钟和管理页与时间线使用同一套样式。Windows 和 Android 记录器内置同一幅珠光图案。

| 元素 | 呈现方式 |
|------|------|
| 珠光背景 | `frontend/assets/pearl-scene.webp` 铺满视口，Glisse 与 AI 玻璃球使用同一张图 |
| 文字与操作 | 石墨文字 `#2b2928`，次级文字 `#665f5c`，珊瑚陶色主操作 `#994b3b` |
| 导航 | 顶部固定可见，主入口直接切页，「更多」打开手工工具、账号和管理入口 |
| 面板 | 20px 基础圆角、半透明白色表面、细边框，提供键盘焦点样式 |
| 手机 | 顶部提供账号导航、AI 和录制按钮，底部切换时间线、项目、设备或周报；点活动展开详情和编辑器 |

---

## 开发指南

### 代码结构

```
campus-ai/
├── backend/                # Flask 后端
│   ├── app.py             # 主入口
│   ├── auth.py            # 设备会话、JWT 与经验系统
│   ├── activity.py        # 活动区间和统计
│   ├── daily_reports.py   # 日报任务
│   ├── config.py          # 配置
│   ├── models.py          # 数据库模型
│   ├── routes/            # 路由
│   │   ├── achievement_routes.py
│   │   ├── activity_routes.py
│   │   ├── ai_routes.py
│   │   ├── auth_routes.py
│   │   ├── pomodoro_routes.py
│   │   ├── search_routes.py
│   │   └── time_routes.py
│   └── tests/             # 测试
│       ├── smoke_test.py
│       └── run.sh
├── collectors/             # Android WebView 和 Windows WebView2 客户端
├── frontend/               # 编入两个客户端的共享界面
│   ├── css/pearl-system.css # 客户端珠光主题与公共导航
│   ├── css/style.css      # 手工工具与账号页面的布局
│   ├── js/
│   │   ├── client.js      # 原生消息桥与公开会话状态
│   │   ├── api.js         # API 封装
│   │   ├── auth.js        # 认证逻辑
│   │   └── utils.js       # 工具函数
│   ├── activity.html      # 混合时间线、项目、设备与周报
│   ├── records.html       # 手工时间记录页
│   ├── ai-report.html     # AI 报告页
│   ├── dashboard.html     # 仪表盘
│   ├── stats.html         # 统计页
│   ├── pomodoro.html      # 番茄钟
│   ├── achievements.html  # 成就页
│   ├── login.html         # 登录
│   ├── register.html      # 注册
│   └── admin.html         # 管理后台
├── deploy/                 # systemd 单元和 Nginx 片段
├── docs/presentations/     # 开题与答辩演示文稿
├── c_lib/                  # C 模块
│   ├── main.c            # 主入口 + JSON 解析
│   ├── hash_table.c/h    # 哈希表
│   ├── linked_list.c/h   # 双向链表
│   ├── queue.c/h         # 队列
│   ├── stack.c/h         # 栈
│   ├── kmp.c/h           # KMP 搜索
│   ├── binary_search.c/h # 二分查找
│   └── Makefile
├── brain/                  # 项目记忆
├── .gitignore
├── requirements.txt
└── run.bat
```

### 添加新 API

1. 在 `backend/routes/` 下创建新路由文件（如 `new_routes.py`）
2. 定义蓝图（Blueprint）和路由
3. 在 `backend/app.py` 中注册蓝图
4. 如有需要，在 `backend/models.py` 中添加数据库表
5. 在前端 `frontend/js/api.js` 中添加 API 调用方法
6. 运行 `sh backend/tests/run.sh` 验证接口和自动日报

---

## 部署指南

服务器仅运行 API。Windows 和 Android 从安装包加载界面。线上服务地址为 `https://campusai.campus3ai.xyz/pearl`，例如客户端请求 `/api/health` 时访问 [HTTPS 健康检查](https://campusai.campus3ai.xyz/pearl/api/health)。使用自有服务器时支持根路径或 `/pearl`，本地开发地址见上文。

1. 在 Linux 上为服务创建无登录权限的系统用户和同名组 `pearl-activity`。准备独立版本目录，将 `backend/*.py`、`backend/routes/*.py` 和 `backend/requirements.txt` 按原结构放入。不要复制开发数据库、测试账号或本地密钥。
2. 在版本目录下用 `python3 -m pip install --target vendor -r backend/requirements.txt` 安装依赖。将 `/opt/pearl-activity/current` 软链接指向已校验的版本目录。数据单独保存在 `/var/lib/pearl-activity/campus.db`。更新前用 SQLite 备份接口创建一致副本。
3. 把 [API 单元](deploy/pearl-activity.service)、[日报单元](deploy/pearl-reports.service) 和 [定时器](deploy/pearl-reports.timer) 复制到 `/etc/systemd/system/`，执行 `systemctl daemon-reload` 和 `systemctl enable --now pearl-activity.service pearl-reports.timer`。先检查 `http://127.0.0.1:52861/api/health`。定时器每五分钟检查待执行任务。只有账号主动开启并配置了服务端模型的任务会调用供应商。
4. 在 Nginx 的 `http` 上下文加载 [限流配置](deploy/pearl-limits.conf)，只在目标 HTTPS 站点的 `server` 中引入 [反向代理片段](deploy/pearl-location.conf)。测试通过后用 `nginx -t && systemctl reload nginx` 重载。核对公网健康检查、登录和事件读写，再验证同域原有路由。
5. 可选配置文件为 `/etc/pearl-activity.env`，仅允许管理员读写。更改配置后重启 API，定时任务下一次运行时读取新配置。回滚程序时先停止定时器和正在执行的任务，再切换版本链接，核对数据库兼容性，重启服务并复查健康接口。

---

## 测试

```bash
sh backend/tests/run.sh
```

测试使用独立数据库和 Flask 测试客户端，覆盖账号、跨日补记、修正撤销、番茄钟、跨端去重、幂等重传、跨午夜热力图、项目规则、徽章进度和 AI 供应商成功及失败路径。供应商响应由测试提供。

运行 `node --test frontend/tests/*.test.mjs` 验证前端时间空档、重叠、午夜边界、活动折叠和项目分布。

Windows 可在 PowerShell 运行 `'smoke_test', 'test_system_visibility', 'test_project_rules', 'test_daily_reports' | ForEach-Object { py -3.13 -X utf8 -B "backend/tests/$_.py" }`。托盘采集分段和离线队列用 `pwsh -File collectors/windows/build.ps1 -Test` 验证。内嵌登录、补记、修正、应用与标题归类、周报、导航和退出用 `-TestClient -TestServer http://127.0.0.1:端口` 对独立测试服务验证。Android 的构建和系统事件测试见[手机端说明](collectors/android/README.md)。

---

## 贡献

欢迎提交 Pull Request！请阅读 [CONTRIBUTING.md](CONTRIBUTING.md) 了解贡献指南。

---

## 许可证

[MIT](LICENSE) © 2026 CampusAI Contributors

---

<div align="center">
  Made with ☕ and 🎓
</div>
