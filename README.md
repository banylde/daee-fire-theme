# 火部 · 四王盗火 题材短线看板

大鹅基金火部（题材短线）的研究看板：纯静态页面 + GitHub Actions 每个交易日盘后抓数。
**只做研究展示，不下单，不构成推荐。** 仓库内没有账户、密钥或真实持仓。短线是负和游戏，实盘前请核对最新交易规则。

页面标题「四王盗火」，副标题「火部 · 题材短线」。

## 结构

- `config.json`：四王只数、仓位、梯队门槛、题材词典、人工催化（`manual_catalyst`）
- `scripts/build.py`：抓最近一个 A 股交易日的涨停结构，写 `data/latest.json`、`data/official.json`，并把当次调仓写入 `data/history.json`（仅 Python 标准库）
- `scripts/enrich.py`：涨停详因、龙虎榜、早盘/尾盘抢筹、概念资金流向。失败标「数据缺失」
- `scripts/strategy_tags.py`：六条 InStock 策略的辅助标签，不参与正式四王
- `scripts/paper.py`：按正式调仓记录做模拟盘，写 `data/paper.json`
- `data/history.json`：正式调仓记录。字段是日期、调入、调出、调仓后权重、原因。只收 `official.json` 里已经发生的调仓
- `.github/workflows/update.yml`：周一至周五北京时间 15:40 和 18:30 各跑一轮，也可在 Actions 页手动 Run workflow
- `index.html` / `manifest.webmanifest` / `sw.js` / `icons/`：前端与 PWA
- `vendor/lightweight-charts/`：净值图用的 TradingView Lightweight Charts™ 5.3.0（Apache-2.0）。来源、版本和校验写在该目录的 README

本地：`python3 scripts/build.py`。指定日期：`ASOF=2026-11-06 python3 scripts/build.py`。

## 本轮已经做的

- 情绪面板：涨停数、跌停数、炸板率、连板高度、昨日涨停股今日平均收益，以及相对前一交易日的断板、跌停增减
- 题材表：按同花顺涨停原因归类，四条（催化、梯队、容量、天数）逐项给「通过 / 未过 / 待人工确认 / 缺数据」
- 股票池：只展示结构，未核实的条件标「缺数据」，状态为「未正式入池」
- 四王：四条没有全部核实时留空，不凑数
- 仓位口径：固定 4 只、四个题材，单只 7.5%，合计不超过 30%。原策略单只 10%–15%、最多 3 只，与「总仓位 ≤30% 且持有四只」对不上，页面写明改成单只 7.5%。退潮日新开仓压到半仓以下（最多 1 只）

催化要人工写入 `config.json` 的 `manual_catalyst`（题材名 → 要点）才算通过。脚本判定不了的保持「待人工确认」。

## 数据源

| 用途 | 来源 | 说明 |
| --- | --- | --- |
| 涨停 / 跌停 / 炸板 / 昨日涨停 | 东方财富 `push2ex.eastmoney.com` 的 `getTopicZTPool`、`getTopicDTPool`、`getTopicZBPool`、`getYesterdayZTPool` | 免费接口，家数以返回的 `tc` 为准 |
| 涨停原因、一字 / T 字 / 换手 | 同花顺 `data.10jqka.com.cn/dataapi/limit_up/limit_up_pool` | 非官方。题材按原因里第一个词典关键词归类 |
| 交易日 | 东财上证指数日 K | 用来确定数据日和前一交易日 |
| 板块成交额 | 东财板块日 K `secid=90.BKxxxx` | 只说明相对前 5 日中位数放大了没有；中军本轮未核 |
| 重点监控 | `mobappconfig.securities.eastmoney.com/emcfg/stock_monitor.json` | 东财整理的在册区间，含基金。已过期摘牌的历史监管可能不在文件里 |
| 交易日备用 | 腾讯财经上证指数日 K，`web.ifzq.gtimg.cn` | 只在东财日 K 失败时用，用来判断最近一个交易日 |
| 涨停池备用 | 同花顺 `data.10jqka.com.cn/dataapi/limit_up/limit_up_pool` | 只在东财涨停池失败或为空时用。连板只认「首板」「N连板」和「N天N板」；天数和板数不同的「N天M板」不算连板，标缺数据 |
| 跌停 / 炸板备用 | 同花顺 `lower_limit_pool`、`open_limit_pool` 的 `total` | 只在东财对应池失败时用，只取家数 |
| 开盘啦题材强度 | `apphq.longhuvip.com` / `apphis.longhuvip.com` | 本环境请求通，但 `list` 为空（`errcode=0`）。缺少 App 设备参数时拿不到强度，**不要把空列表当成「没有题材」** |

数字都来自上述接口。对不上或没抓到的字段写「缺数据」，不补造。备用源只在主源失败时启用，成功日仍用东财涨停池。

下面几项目是附加数据。接口失败时字段写「数据缺失」，构建继续，股票池和四王都不删行。

| 用途 | 来源 | 失败时 |
| --- | --- | --- |
| 涨停揭密（短原因、详因） | 同花顺 `zx.10jqka.com.cn/event/api/getharden` 与 `stockreason/id` | 短原因回退到涨停池里已有的 `reason_type`；详因标数据缺失。题材归类仍只用涨停池原因，不用揭密接口改写四王 |
| 龙虎榜 | 东财 `datacenter-web.eastmoney.com` 的 `RPT_DAILYBILLBOARD_DETAILSNEW` | 整表和池内龙虎榜列标数据缺失 |
| 早盘 / 尾盘抢筹 | 通达信公开竞价接口 `excalc.icfqs.com` 的 `JJQC`。请求体里的 Token 用字面量 `public`，不是账户或券商密钥 | 对应半日标数据缺失。接口成功但不在前 100 名的，写「未上榜」 |
| 概念资金流向 | 东财 `push2.eastmoney.com` 概念板块（`m:90 t:3`）今日主力净流入 | 题材表该列和资金卡片标数据缺失。匹配结果不参与「正式可做」 |
| 策略标签用的日 K | 东财日 K，失败改腾讯 `web.ifzq.gtimg.cn`，再失败改新浪 | 该只股票的策略标签标数据缺失，股票仍留在池里 |
| 模拟盘基准 | 腾讯沪深300 `sh000300`、创业板指 `sz399006`，失败再走新浪 | 对应基准标数据缺失，模拟盘自身净值仍保留 |

## 借鉴 InStock

策略标签和上述抓取所对照的规则、字段，来自开源项目 [InStock](https://github.com/myhhub/stock)（作者 myh，Apache-2.0）。许可文本在 `licenses/InStock-Apache-2.0.txt`。移植文件的开头写了对应的上游路径。

这里只借用规则和公开接口的取数方式，用 Python 标准库写进脚本。不部署 InStock 的服务，不用它的数据库，也不连接任何券商。

六条标签是：放量上涨、停机坪、回踩年线、突破平台、无大幅回撤、均线多头。它们只出现在候选池，页面上可以按标签筛表。正式四王仍只看催化、梯队、容量、天数和情绪，阈值没有改。

## 模拟盘

`data/paper.json` 用虚拟资金按 `data/history.json` 里的正式名单和权重复盘。

- 初始资金 100 万。收盘确认信号，下一交易日开盘价成交（T+1 open）
- 模拟盘现已遵循 A 股 T+1：买入当日的股份当日不可卖，下一上交所交易日才可卖；卖出款当日可以再买，交收另计且不重复入账
- 佣金万 3，买卖都收；滑点 0.1%，买在开盘价之上、卖在开盘价之下，价格四舍五入到分；卖出另收印花税 0.05%
- 整手：普通股票 100 股，科创板 200 股。同一份权重如果第二天没有变化，不再交易
- 涨停开盘买不进，跌停开盘卖不出，这笔单顺延到之后能成交的交易日
- 记录持仓、流水、每日净值、累计收益、最大回撤，并与沪深300、创业板指对比
- 没有平仓时，胜率、盈亏比、最大单笔亏损保持空值，不编造

这是记账，不是下单。正式四王一直为空时，模拟盘就停在现金。

净值曲线用仓库里的 TradingView Lightweight Charts™ 5.3.0（`vendor/lightweight-charts/lightweight-charts.standalone.production.js`，standalone IIFE，Apache-2.0）。页面只读 `data/paper.json` 已有的 `nav`、`hs300_nav`、`cyb_nav`，不另拉行情，也不为缺失的基准补数。脚本没有加载成功时，改回页面自带的 SVG 曲线，并写明原因。

## 纸面成交约定

信号在信号日收盘后计算，纸面成交记在下一交易日开盘（T+1 open）。涨停买不进，跌停卖不出。这是记账约定，不是下单。胜率、盈亏比、最大单笔亏损在没有平仓记录时保持空值，不编造。

## 数据过期

数据日落后于最近一个已收盘的 A 股交易日时，`data/latest.json` 写 `"stale": true`，页面顶部显示「数据过期」。东财涨停池和同花顺备用都失败，或交易日历主源和备用都失败时，同样把上一份 `latest.json` 标成 `stale: true` 再写回，不改里面的行情数字，也不新编报价。页面在 `stale` 为真，或 `data_date` 早于 `expected_date` 时展示这面旗。

同花顺与东财的涨停家数偶尔差 1–2 只（口径或延迟）。梯队个数以「东财涨停池 ∩ 同花顺原因归类」为准，情绪里的涨停家数用东财 `tc`。

## 海外 Runner 取不到时

GitHub 托管 Runner 在海外，东财或同花顺可能超时、重置连接。主源失败时按上一节改用备用源。主源和备用都失败时，脚本把上一份数据标成 `stale: true` 并正常结束，让页面显示「数据过期」，**不会改用猜的数字**。页面顶部仍会列出失败项。

替代：

1. 在能访问东财、同花顺的机器上运行 `python3 scripts/build.py`，把生成的 `data/*.json` 提交到 `main`。
2. 页面只读仓库里的 JSON，不在浏览器里直连行情源。
3. 开盘啦继续空返回时，维持「不用开盘啦」；题材仍以同花顺原因为准，词典不够就改 `config.json`。

## GitHub Pages

与「八友御风」「五绝归山」相同，站点文件在仓库根目录，没有构建步骤。

1. 仓库 Settings → Pages → Build and deployment → **Deploy from a branch**
2. Branch 选 `main`，Folder 选 `/ (root)`，保存
3. 站点为 `https://banylde.github.io/daee-fire-theme/`
4. Actions 推送 `data/latest.json` 后刷新即可。手机浏览器可「添加到主屏幕」

## Vercel（可选，与风部相同）

Framework Preset 选 Other，Build Command 和 Output Directory 留空。`vercel.json` 只给 `data/` 和 `sw.js` 加了 no-cache。

## 门槛补齐（本 PR）

- 每个交易日把收盘涨停写入 `data/history/daily/YYYY-MM-DD.json`，用连续活跃天数判定「启动/加速第 2–4 天」（`day_min`/`day_max`）。
- 容量：已绑定板块的成交额 ≥ 前 5 日中位数 × `amp_ratio`，且有合格中军（流通市值 `float_mid_min_yi`–`float_mid_max_yi` 亿且收盘 > MA20）。
- 四条全过后，按龙一/龙二 + 收盘 > MA20 写入 `official.json`（此前即使题材名入选也从不写股票代码）。
- 催化仍须鹅哥写入 `manual_catalyst`。未绑定板块的题材容量保持缺数据。
- missing / manual 不等于 pass，不凑数。

## 下一轮

- 为机器人 / 半导体 / 算力等题材绑定经确认的东财板块代码
- 硬过滤：近 20 日日均成交额 > 2 亿；30 日内减持、立案、业绩暴雷公告
- 正式入选后的次日观察买点（涨停价或关键支撑，高开超过 8% 不追）和止损位
- 模拟盘已按正式调仓记录记账。胜率、盈亏比、最大单笔亏损仍要有平仓才算，没有就保持空值。调入调出写在 `data/history.json`

## 已知数据缺口

- 龙虎榜多在 16:30 之后才齐。15:40 那一轮经常是数据缺失，18:30 再跑一次补
- 抢筹只覆盖接口返回的前 100 名
- 日 K 优先东财，这条线路在海外 Runner 上经常断开，实际多用腾讯前复权。成交额门槛按 InStock 用收盘价乘以股数，不是交易所成交额字段
- 停机坪的上游注释写「必须是放量上涨」，代码调用的是海龟 `check_enter`（收盘为近 15 日最高）。这里按代码移植，所以涨幅超过 9.5% 即可，20% 涨跌幅的股票并不是要封死涨停
- 无大幅回撤的上游把前一日开盘价初值设成 -1000000，第一根 K 线会永远被判失败。本仓库只在前开盘价为正时才做「两日高开低走」比较
- 回踩年线要 250 根 K 线。次新股不够长时这条标签就是未命中，不是数据缺失
- 模拟盘不设最低佣金 5 元，也不模拟分红和部分成交。正式名单为空时净值是一条现金直线。交易日历用近期上证指数日 K（东财，失败则腾讯），缺失时 T+1 锁定不成交、卖出款保持待交收，不把普通工作日猜成开市

## 风险

短线是负和游戏。本看板是个人研究工具，不是推荐，也不连接任何交易账户。
