import argparse
from contextlib import closing
from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
import sqlite3
import time

import requests
from apscheduler.schedulers.blocking import BlockingScheduler
from dotenv import load_dotenv
from market import BARS, SPOT, SWAP, analyze, snapshot

ROOT = Path(__file__).resolve().parent
WATCHLIST = (
    ("NVDA 永续", "NVDA-USDT-SWAP", None),
    ("XAU 黄金永续", "XAU-USDT-SWAP", None),
    ("BTC 永续", SWAP, SPOT),
    ("SPCX 永续", "SPCX-USDT-SWAP", None),
    ("AAPL 永续", "AAPL-USDT-SWAP", None),
    ("TSLA 永续", "TSLA-USDT-SWAP", None),
    ("XAG 白银永续", "XAG-USDT-SWAP", None),
    ("QQQ 永续", "QQQ-USDT-SWAP", None),
)


def demo(now, primary=SPOT, confirmation=SWAP):
    candles = {}
    for bar, seconds in BARS.items():
        end = int(now)//seconds*seconds
        candles[bar] = [[(end-i*seconds)*1000,100,100.5,99.5,100,10,0,0,"1"] for i in range(1,251)]
    markets = {inst: candles for inst in (primary, confirmation) if inst}
    return dict(candles=markets, ticker=dict(last=100,ts=int(now*1000),
                vol24h=2880), funding=None, oi=None)


def summary(why):
    # Model can only select a pre-approved paraphrase of the rule explanation.
    choices = [why, {"现货与永续趋势一致，5分钟放量突破":"多周期向上，短线突破获量能确认",
                     "15分钟与1小时趋势一致，5分钟放量突破":"两个周期向上，短线突破获量能确认",
                     "趋势、动量和放量突破尚未同时确认":"多项确认条件尚未齐备",
                     "跌破支撑、动量过热或短线波动过大":"支撑、动量或波动指标触发风险条件"}[why]]
    try:
        r = requests.post("https://api.openai.com/v1/chat/completions",
            headers={"Authorization":"Bearer "+os.environ["OPENAI_API_KEY"]},
            json={"model":os.getenv("OPENAI_MODEL","gpt-4o-mini"),
                  "messages":[{"role":"user","content":"选出更简洁的等义摘要，仅输出索引0或1："+str(choices)}]},
            timeout=10)
        r.raise_for_status()
        return choices[int(r.json()["choices"][0]["message"]["content"].strip()=="1")]
    except (requests.RequestException, KeyError, ValueError, IndexError):
        logging.warning("摘要不可用，使用规则原文")
        return why


def run(args):
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    sections = [f"{'【模拟】' if args.demo else ''}{len(WATCHLIST)} 标的行情观察 · {stamp}"]
    rows = []
    deadline = time.monotonic() + 230
    for name, primary, confirmation in WATCHLIST:
        raw = None
        metrics = None
        label = None
        if time.monotonic() >= deadline:
            section = f"{name}｜本轮采集超时"
        else:
            try:
                raw = (demo(time.time(), primary, confirmation) if args.demo else
                       snapshot(primary, confirmation, derivatives=primary == SWAP))
                metrics, label, why = analyze(raw, time.time(), primary)
                fast = metrics[primary]["5m"]
                if args.ai and primary == SWAP:
                    why = summary(why)
                section = (f"{name}｜{label}｜{float(raw['ticker']['last']):,.2f} USDT\n"
                           f"观察收盘高于 {fast['resistance']:,.2f}，跌破 {fast['support']:,.2f} 失效\n"
                           f"RSI {fast['rsi']:.0f} · 量比 {fast['volume']:.2f}｜{why}")
                if raw.get("funding"):
                    section += f"｜资金费率 {float(raw['funding']['fundingRate']):.4%}"
            except (requests.RequestException, ValueError, KeyError, IndexError, TypeError) as error:
                metrics, label = None, None
                logging.warning("%s 行情不可用 (%s)", primary, type(error).__name__)
                section = f"{name}｜行情缺失或过期，本轮跳过"
        sections.append(section)
        rows.append((stamp, json.dumps(raw), json.dumps(metrics), label, section, primary))
    report = "\n\n".join(sections)
    folder = ROOT/"data"
    folder.mkdir(exist_ok=True)
    with closing(sqlite3.connect(folder/("demo.sqlite" if args.demo else "btc.sqlite"))) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS reports(ts TEXT, inputs TEXT, metrics TEXT, signal TEXT, report TEXT)")
        if "instrument" not in {column[1] for column in db.execute("PRAGMA table_info(reports)")}:
            db.execute("ALTER TABLE reports ADD COLUMN instrument TEXT NOT NULL DEFAULT 'BTC-USDT'")
        db.executemany("INSERT INTO reports (ts,inputs,metrics,signal,report,instrument) VALUES(?,?,?,?,?,?)", rows)
    print(report, flush=True)
    if not any(row[3] for row in rows):
        raise RuntimeError("本轮所有标的均无有效行情")
    if args.send:
        url = "https://api.telegram.org/bot"+os.environ["TELEGRAM_BOT_TOKEN"]+"/sendMessage"
        response = requests.post(url, json={"chat_id":os.environ["TELEGRAM_CHAT_ID"],"text":report},timeout=10)
        if response.status_code == 429:
            delay = int(response.json().get("parameters",{}).get("retry_after",1))
            if 0 <= delay <= 30:
                time.sleep(delay)
                response = requests.post(url,json={"chat_id":os.environ["TELEGRAM_CHAT_ID"],"text":report},timeout=10)
        if not response.ok or not response.json().get("ok"):
            raise RuntimeError("Telegram 推送失败")


def main():
    load_dotenv(ROOT/".env")
    parser = argparse.ArgumentParser()
    for name in ("once","demo","send","ai"):
        parser.add_argument("--"+name,action="store_true")
    args = parser.parse_args()
    if args.demo and (args.ai or args.send):
        parser.error("模拟模式禁止外部服务")
    if args.send and not all(os.getenv(k) for k in ("TELEGRAM_CHAT_ID","TELEGRAM_BOT_TOKEN")):
        parser.error("请先配置 Telegram 两项环境变量")
    logging.basicConfig(level=logging.INFO,format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[logging.StreamHandler(),logging.FileHandler(ROOT/"observer.log",encoding="utf8")])
    def job():
        try:
            run(args)
            return True
        except Exception as error:
            logging.error("本轮失败 (%s)，检查网络、系统时钟和配置",type(error).__name__)
            return False
    if args.once:
        return int(not job())
    scheduler = BlockingScheduler(timezone="UTC")
    scheduler.add_job(job,"cron",minute="*/5",second=12,max_instances=1,coalesce=True,misfire_grace_time=45)
    try:
        scheduler.start()
    except KeyboardInterrupt:
        if scheduler.running:
            scheduler.shutdown(wait=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

