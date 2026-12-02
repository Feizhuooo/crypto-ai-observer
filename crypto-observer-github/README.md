# Crypto AI Observer

每五分钟生成一份八标的简报。观察 NVDA、XAU、BTC、SPCX、AAPL、TSLA、XAG、QQQ 的 USDT 永续。行情来自 OKX 公开接口，只需网络和准确的系统时钟。所有信号均为行情观察，没有下单功能。

## 首次运行

安装 64 位 Python 3.12，在本文件所在目录打开 PowerShell，依次运行：

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python -m unittest -v
.\.venv\Scripts\python -X utf8 observer.py --once --demo
.\.venv\Scripts\python -X utf8 observer.py --once
```

前一条报告使用模拟数据，后一条读取真实行情。两者都只打印和存档。去掉 `--once` 后，APScheduler 在每个 UTC 五分钟边界过 12 秒执行，首次执行在下一个边界。保持电脑唤醒、窗口打开，只运行一个实例。按 Ctrl+C 停止；正在进行的请求可能需要片刻结束。

## 开启 Telegram 私聊推送

1. 在 Telegram 打开官方 @BotFather，发送 /newbot，按提示设置名字和用户名，复制 token。
2. 首次配置运行 `Copy-Item .env.example .env`，用记事本在本地 .env 填写 TELEGRAM_BOT_TOKEN。已有 .env 时直接编辑。此文件包含明文密钥，请仅保存在个人账户可读的位置，不要分享或提交。
3. 打开刚创建的机器人私聊，按 Start，发送任意文字。运行 `.\.venv\Scripts\python chat_id.py`，从自己的私聊记录复制数字 ID 到 TELEGRAM_CHAT_ID。无结果时重新给机器人发消息。此助手仅读取更新。
4. 也可以直接设置同名环境变量，它们优先于本地文件。确认收件人后自行启动：

```powershell
.\.venv\Scripts\python -X utf8 observer.py --send
```

不带 --send 时始终关闭推送。Telegram 明确限流时按其等待时间（最多 30 秒）重试一次；发送结果不明时保留本地报告，避免重复推送。

## 数据和规则

每个标的请求 5m、15m、1H 各 300 根 K 线，仅计算已收盘的连续序列，至少 200 根。BTC 以永续报价和价位为主，并用现货确认趋势。现价时间戳最多落后 90 秒，上一根已收盘 K 线必须处在最近完成的周期。行情过期或缺失时跳过该标的。BTC 的资金费率、持仓量是可选存档快照。行情请求间隔至少 250 毫秒，失败最多尝试三次。

EMA20/50/200 从首根收盘价递推。RSI 和 ATR 用 Wilder 14 周期平滑。MACD 使用 12、26、9，柱值为差值减信号线。量比为本根成交量除以前 20 根均量；支撑、阻力取之前 20 根最低、最高点。

- 风险偏高优先。现价跌破支撑、5m RSI ≥ 75 或 ATR / 现价 ≥ 1.5% 即触发。
- 买入观察要求标的的 15m、1H 收盘均高于 EMA20 > EMA50 > EMA200，5m RSI 在 50–68，MACD 柱为正、量比 ≥ 1.2，最新收盘和现价都高于阻力。BTC 还要求现货两个周期满足同样的 EMA 趋势条件。
- 其余为观望。报告给出收盘突破观察位与多头失效位。阈值是可检查的初始设定，尚未经过收益回测。

报告时间使用 UTC（北京时间加 8 小时）。data/btc.sqlite 的 reports 表每轮为每个标的保存一条记录，包含 instrument（OKX 代码）、时间、原始输入、各周期指标、信号和报告片段。旧 BTC 记录继续保存在同一文件。模拟数据单独写入 data/demo.sqlite。observer.log 记录运行和故障，不写 token。长期运行请关注磁盘空间。

## 可选 OpenAI 摘要

默认只用本地模板，无 API 费用。需要时单独配置 OPENAI_API_KEY 和可用的 OPENAI_MODEL，启动时加 --ai。模型仅在两种等义中文措辞中选取简短说明，不能改变信号或价位。调用失败使用原文。ChatGPT Plus 不包含 API 用量，API 单独计费。[OpenAI 费用说明](https://help.openai.com/en/articles/6950777-what-is-chatgpt-plus)

数据字段参见 [OKX API 文档](https://www.okx.com/docs-v5/en/)。
