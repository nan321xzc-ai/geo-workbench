# GEO 工作台 · geo-workbench

**👉 [在线演示](https://nan321xzc-ai.github.io/geo-workbench/)**（Mock 演示数据，点开就能看看板长什么样；完整功能 clone 后本地运行）

> **English:** An open-source, self-hosted **GEO (generative engine optimization)**
> workbench. It samples what AI assistants actually answer about your brand
> (search first, then ask), measures mention rate / share of model / rank,
> attributes the gap to competitors, and drafts per-channel content —
> **never publishing without a human review**. Pure Python standard library
> + SQLite, zero dependencies, no Docker, no SaaS, your data stays local.
>
> Quick start (Python 3.10+, nothing to `pip install`):
> ```bash
> git clone https://github.com/nan321xzc-ai/geo-workbench.git
> cd geo-workbench
> python -m geo init --fresh --demo   # offline demo data, no network, no cost
> python -m geo serve --open          # dashboard at http://127.0.0.1:8765
> ```

![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)
![Zero dependencies](https://img.shields.io/badge/dependencies-none-brightgreen)
![License: MIT](https://img.shields.io/badge/license-MIT-green)

**开源、自托管、零依赖的 GEO（Generative Engine Optimization，生成式引擎优化）工作台。**

持续监测「你的品牌在 AI 回答里有没有被推荐」，找出竞品靠什么被推荐，再产出对应内容。

```
监控现状 → 找出差距 → 生产内容 → 喂给 AI → 再监控
```

纯 Python 标准库 + SQLite + 手写 SVG 看板。不装 Docker、不装 Node、不连任何 SaaS，
`git clone` 之后两条命令就能跑，数据全部待在自己电脑上。

![工作台首页](docs/screenshots/home.png)

---

## 为什么做这个

GEO 这两年问的人很多，但真做起来，八成时间花在脏活上：
换着问法去问各种 AI、把回答一条条抄下来、对着表格数「提到我没」、猜竞品为什么被推荐、
写稿、改稿、发出去、过两周再问一遍——**同样的动作，每周重复一遍**。

市面上的 GEO 服务大多是个黑盒：给你一份月度报告，中间怎么采样、怎么归因看不见，
口径改不了，结论也没法复核。买过一轮，效果基本靠运气。

所以把这套 SOP 做成了系统：**机器做重复劳动**（采样、解析、归因、出稿、复测），
**人只做两件事**——判断该写什么，决定能不能发。

## 它解决什么问题

| 你真正想问的 | 工作台怎么答 |
|---|---|
| 品牌在 AI 回答里到底被不被推荐？ | 提及率 / Share of Model / 平均出场位次，按天看趋势 |
| 竞品凭什么被推荐？ | 竞品标签 + 信源分布 + 结构性归因，落到 P0 / P1 内容角度 |
| 没被推荐，是内容问题还是收录问题？ | 背离诊断：外部提及率 × 站内就绪度（6 项 / 100 分） |
| 那到底该写什么？ | 每个缺口给一个具体角度，按平台字数生成草稿 |
| 生成的稿子会不会瞎编？ | 数字 / 型号 / 机构回查品牌知识库，查不到就重写，最多 3 次，仍不行就删句 |
| 发布呢？ | **不自动发布**。人工审核通过后推给下游（GEOFlow 或任何 HTTP API） |

## 一条闭环，四个动作

```
① 提问库            ② 采集                    ③ 归因                  ④ 出稿
用户真会问的问题  →  搜索 + 模型，存原始回答  →  提及/位次/情感/标签  →  角度 × 渠道 → 草稿
（五类意图）         （带联网检索，不是模型记忆）  （缺什么、为什么缺）      （审核后才进发布链路）
```

**必须先检索再问答**：直连模型 API 有训练截止期，新品牌它压根不知道；只问模型，
拿到的是「模型记忆」，不是「此刻的真实推荐」。工作台每次采集都是先联网检索，再让模型读完片段回答。

**缺口分析看竞品，不看自己**：核心问题不是「我为什么没被推荐」，而是「竞品靠什么被推荐」。
模型用来形容竞品的那些词，就是 AI 认可的加分项。

**绝不自动发布**：模型会编造数据，多数平台也没有官方发布 API，自动化容易触发风控降权。
工作台把「写」和「发」之间那道人工审核，当成功能而不是瓶颈。

---

## 一分钟跑起来

需要 Python 3.10+，不需要 pip install 任何东西。

```bash
git clone https://github.com/nan321xzc-ai/geo-workbench.git
cd geo-workbench

# 1. 初始化数据库，铺 6 天离线演示数据（不联网、不花钱）
python -m geo init --fresh --demo

# 2. 打开看板
python -m geo serve --open
```

`serve --open` 会自动打开浏览器；手动打开的话，地址是本机
`127.0.0.1:8765`（这是你自己电脑上的本地地址，服务跑起来后才有，
不是在线演示链接）。

Windows 上也可以直接双击 **`启动工作台.bat`**：起服务 + 自动开浏览器，
关掉那个黑窗口服务就停了；已经在跑时再双击，只会打开页面，不会起第二个实例。

演示数据由内置 Mock 生成，用来验证链路和看板。换成真实数据只要改两处配置（见下）。

### 东西都在哪

| 内容 | 位置 |
|---|---|
| 程序 | `geo/` |
| 数据（所有采集、草稿、审计） | `data/geo.db` |
| 导出的报告 / sitemap / llms.txt | `out/` |
| 品牌与问题库 | `config/brands.json` |
| 模型 Key、检索配置 | `config/settings.json` |

备份只需要拷 `data/geo.db` 和 `config/` 两个东西。

---

## 界面

### 概览：趋势、竞品份额、信源高地

![概览](docs/screenshots/overview.png)

### 缺口：不是「我没被推荐」，是「竞品凭这个被推荐」

![缺口分析](docs/screenshots/gaps.png)

### 草稿：角度 × 渠道，人工审核后才进发布链路

![草稿列表](docs/screenshots/drafts.png)

### 审核：字数、平台写法、发布前自查清单

![草稿审核](docs/screenshots/draft-detail.png)

### 对接下游：七段流水线里，本机负责哪几段

![GEOFlow 对接](docs/screenshots/geoflow.png)

其它页面：问题库、运行记录（批次可回溯）、诊断（背离 2×2）、AI 信源、设置。
`Ctrl K`（或 `/`）是全局搜索：页面、问题、草稿、批次都能直接跳。

长任务都在后台线程跑，进度写进 `jobs` 表，前端每 1.5 秒轮询；
进程重启时，之前没跑完的任务和批次会被标成「中断」，不会卡在「运行中」。

---

## 接真实模型与检索

编辑 `config/settings.json`（可以参考 `config/settings.example.json`）：

```json
{
  "llm": {
    "provider": "openai",
    "base_url": "https://api.deepseek.com/v1",
    "api_key": "sk-你的key",
    "model": "deepseek-chat"
  },
  "search": {
    "provider": "tavily",
    "api_key": "tvly-你的key"
  }
}
```

也可以完全不把 key 写进文件，用环境变量（推荐，便于定时任务和 CI）：

```bash
export GEO_LLM_PROVIDER=openai
export GEO_LLM_BASE_URL=https://api.deepseek.com/v1
export GEO_LLM_API_KEY=sk-...
export GEO_LLM_MODEL=deepseek-chat
export GEO_SEARCH_PROVIDER=tavily
export GEO_SEARCH_API_KEY=tvly-...
```

支持范围：

| 组件 | 可选项 |
|---|---|
| `llm.provider` | `openai`（任何 OpenAI 兼容端点：DeepSeek / Kimi / 通义 / 硅基流动 / 火山方舟兼容网关）、`mock` |
| `search.provider` | `tavily`、`ddg`（DuckDuckGo HTML，免费但易限流）、`qwen`（通义联网搜索）、`doubao`、`mock` |

先验证连通性：

```bash
python -m geo config show
python -m geo run --limit 2 --fast     # --fast：正则没命中就跳过模型解析，省钱
```

> 正式跑建议去掉 `--fast`，让模型把每条回答都解析一遍（位次、情感、竞品标签都靠它）。

---

## 指标口径

| 指标 | 定义 | 怎么用 |
|---|---|---|
| 提及率 | 提到你的回答数 / 总回答数 | 主指标，看趋势不看单日 |
| Share of Model | 你的提及次数 / 所有品牌提及次数 | 衡量你在 AI 推荐池里的份额 |
| 平均出场位次 | 你在被提及品牌中的平均排序 | 越靠前越容易被当成首选 |
| 分意图提及率 | 每类问题下的提及率 | 找「哪类问题最缺你」 |
| 信源分布 | 检索结果里的域名分布 | 决定内容该发到哪 |
| 竞品标签 | 模型用来形容竞品的词 | 这些词就是 AI 认可的「加分项」 |

**信源分布统计的是「模型能看到的检索结果」，不等于「模型实际引用了的来源」。**
要更准，可以在解析阶段让模型同时输出 `cited_sources`，`mentions` 表结构已预留。

---

## 站内就绪度：内容问题，还是收录问题

只看提及率，你知道「没被推荐」，但说不出**为什么**。加一根轴就能定性：

```
y 轴 = 外部提及率    工作台自己采集的真实 AI 回答
x 轴 = 站内就绪度    llms.txt / sitemap / robots / 结构化数据 自检
```

| | 提及率高 | 提及率低 |
|---|---|---|
| **就绪度高** | **双高 · 份额战**：改盯 Share of Model 和位次 | **内容没被引用**：基建没问题，是叙事/角度问题 |
| **就绪度低** | **曝光靠外部**：第三方渠道在起作用，站点改版就掉 | **双低 · 冷启动**：先修地基，别急着量产 |

**就绪度 6 项（满分 100）**

| 项 | 分值 | 判据 |
|---|---|---|
| AI 爬虫放行 | 25 | 10 个爬虫（GPTBot / OAI-SearchBot / ClaudeBot / PerplexityBot / Bytespider…）在 robots.txt 的放行比例 |
| llms.txt | 20 | 存在（0.6）+ 有 5 条以上链接或 3 个以上章节（0.4） |
| sitemap | 15 | 可解析且含 `<loc>` |
| 结构化数据 | 15 | JSON-LD（0.7）+ canonical（0.3） |
| 标题与摘要 | 10 | title / description / og |
| 基础可抓取性 | 15 | 200 响应、无 noindex、有 H1、正文够长 |

```bash
python -m geo audit --brand yunshan --url https://你的域名     # 就绪度自检
python -m geo diagnose --brand yunshan                        # 背离诊断
python -m geo llms --brand yunshan                            # 按 sitemap 生成 llms.txt 草稿
python -m geo sitemap --brand yunshan --max-pages 100         # 站点没有 sitemap 时先补一个
```

`llms.txt` 是给 AI 读的站点摘要（[llmstxt.org](https://llmstxt.org) 约定）：
一段开场说明 + 分组的链接清单，告诉模型「第一次来先看哪几页」。
它是就绪度里最容易补、分值又最高的一项（20 分）。

---

## 命令清单

```bash
python -m geo init [--fresh] [--demo] [--days 6]   # 初始化（--fresh 清库重建）
python -m geo run [--limit N] [--intent discovery] [--fast]   # 采集 → 解析 → 分析
python -m geo analyze [--brand KEY]                # 只重新分析
python -m geo gaps                                 # 终端看缺口结论
python -m geo drafts [--top 3] [--channel 知乎]    # 按缺口出草稿（每角度 × 每渠道）
python -m geo report [--out 路径]                  # 导出单文件 HTML 报告
python -m geo serve [--port 8765] [--open]         # 本地看板
python -m geo status                               # 配置与数据概况
python -m geo prompts [--generate 10] [--add "问题"]  # 问题库管理 / 用模型扩充
python -m geo brand list                           # 品牌管理
python -m geo config show                          # 配置查看
python -m geo schedule --every 24h [--full]        # 内置定时循环（--full 顺带出草稿）
python -m geo push [--limit 3] [--dry-run]         # 把 approved 草稿推给下游
python -m geo sync                                 # 读回下游侧文章状态
python -m geo audit / diagnose / llms / sitemap    # 就绪度与收录诊断
python -m geo kb import --dir knowledge/我的品牌      # 品牌知识库：导入 Markdown
python -m geo kb stats                               # 段数 / 字数
python -m geo kb search "布线要点"                    # 二元组检索
python -m geo import --file vis.csv                # 导入外部可见度数据对账
```

改品牌：直接编辑 `config/brands.json` 后重跑 `python -m geo init`（幂等，不会重复插问题）。

---

## 和下游内容系统对接

本机只做**上游**：监测、归因、诊断、出角度。真正的内容工程、质检、多站发布交给下游
（例如开源的 [GEOFlow](https://github.com/yaojinggang/GEOFlow)，PHP / AGPL-3.0，独立运行）。
两边只靠 HTTP 松耦合，不合并代码，也不引入 PHP / Postgres / Redis 依赖。

```
本机工作台                     下游（GEOFlow 等）
监控 / 采集 / 分析              知识库 → 成稿 → 质检 → 审核 → 发布
出缺口 / 出角度 / 出草稿   →    自有站 + 托管站 + WordPress
再复测提及率               ←    发布结果
```

两种交接方式：

| 方式 | 推的是什么 | 什么时候用 |
|---|---|---|
| `push`（草稿 → 文章） | 我们写好的成品稿 | 想把控每一句话，只借下游的审核与发布 |
| `push --tasks`（角度 → 任务） | **生产指令**：角度写进标题库，任务挂在提示词 + 知识库 + 模型上 | 想用下游的生产力：质检门禁、配图、模板、多站分发 |

```bash
python -m geo push --dry-run       # 先看 payload 长什么样
python -m geo push --limit 3       # 只推 approved 的草稿
python -m geo sync                 # 读回状态
python tools/mock_geoflow.py --port 18080   # 本地假服务，不用装下游也能测
```

- **幂等**：每篇草稿的幂等键固定 `geo-draft-<id>`，重复 push 不会重复建稿
- **只推 approved**：保持「人工审核后才进入发布链路」这条红线
- 配置见 `config/settings.json` 的 `geoflow` 段，或用环境变量 `GEOFLOW_BASE_URL` / `GEOFLOW_TOKEN`

---

## 边界与合规

- **不自动发布**：草稿状态 `pending → approved / rejected`，发布由人完成。AI 生成内容常编造数据，自动发出去是给自己挖坑。
- **不做「GEO 投毒」**：伪造专家、编造数据短期有效，但模型侧和平台的清洗在加强，长期是负资产。用真实数据、可署名、结构清晰的内容去竞争引用位。
- **看板默认只监听 `127.0.0.1`**。要给同事演示用 `启动演示.bat`：监听局域网 + 自动生成管理密码和访客密码，访客只能看、所有按钮不执行、Key 一个字符都看不到。
- 检索来源的抓取频率请遵守对方服务条款。

---

## 目录结构

```
geo-workbench/
├── geo/
│   ├── cli.py        # 命令行
│   ├── collect.py    # ① 采集（先检索，再问答）
│   ├── parse.py      # ② 解析（提及 / 位次 / 情感 / 标签）
│   ├── analyze.py    # ③ 归因（提及率、Share of Model、缺口）
│   ├── generate.py   # ④ 草稿（角度 × 渠道，字数控制）
│   ├── facts.py      # 反虚构：数字回查知识库
│   ├── kb.py         # 品牌知识库（切分 + 检索，按品牌隔离）
│   ├── siteaudit.py  # 站内 AI 抓取就绪度（6 项 100 分）
│   ├── divergence.py # 背离诊断
│   ├── llms.py       # llms.txt 草稿
│   ├── bridge.py     # 推送到下游
│   ├── server.py     # 本地看板（stdlib http.server）
│   ├── render.py     # 页面渲染
│   └── charts.py     # 手写 SVG 图表
├── config/
│   ├── brands.json            # 品牌 + 别名 + 竞品 + 问题库（示例品牌，改成你自己的）
│   └── settings.example.json  # 模型 / 检索 / 渠道 / 字数
├── tools/
│   ├── mock_geoflow.py        # 下游假服务，本地验证推送
│   └── build_kb_package.py    # 品牌知识库 → 带向量的导入包
├── docs/screenshots/
└── data/geo.db                # 运行时生成，不进 git
```

数据表：`brands` → `prompts` → `runs` → `mentions`；`gaps`（缺口）、`drafts`（草稿）、`jobs`（后台任务）。

---

## 定时运行

内置：

```bash
python -m geo schedule --every 6h --full
```

或用系统计划任务（更稳，进程崩了会重启）。定时任务里建议用环境变量注入 key，别写进 `settings.json`。

**它就是前台进程，不是系统服务**：关掉窗口就停。

---

## 常见问题

**Q：演示数据里的提及率能信吗？**
不能，它只用来验证链路通不通。Mock 的规则很简单：提问里点了品牌名就一定「提到」；没点名的按固定种子随机约 45%。
所以**发现型的覆盖率（≈45%）才是它模拟的真实水位**，点名的那几条属于被动命中，别拿总数当成绩。

**Q：换成真实模型后解析结果不准？**
先看 `runs` 表里的原始回答，再调 `geo/prompts.py` 里 `PARSE_SYSTEM` 的 JSON 结构。多数偏差来自品牌别名不全。

**Q：想监控多个 AI 引擎（豆包 / ChatGPT / Perplexity）？**
`runs.engine` 字段已预留。复制几份 llm 配置，跑多轮采集时写入不同 `engine` 值，看板按 engine 分组即可扩展。

**Q：数据会撑爆吗？**
一天 12 个问题 ≈ 12 条 run + 若干 mention 行，SQLite 完全够用；`runs.answer` 是主要体积，十万级再说。**需要历史对比就先别清库。**

---

## 为什么技术栈这么朴素

没有 React、没有 ORM、没有 Docker、没有前端构建。
一个 `http.server` + 手写 SVG + 一份 SQLite，`git clone` 完就能跑，改一行 Python 就生效。

这类工具真正的成本从来不是框架，而是**你能不能看懂每个数字是怎么算出来的**。
朴素一点，好核查。

---

## License

MIT。随便用、随便改、随便商用，不用署名。
如果拿它做了点什么，欢迎来 [Issues](https://github.com/nan321xzc-ai/geo-workbench/issues) 说一声你改成了什么样。

---

