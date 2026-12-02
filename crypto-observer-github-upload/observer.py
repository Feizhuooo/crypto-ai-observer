import argparse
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


def demo(now):
    candles = {}
    for bar, seconds in BARS.items():
        end = int(now)//seconds*seconds
        candles[bar] = [[(end-i*seconds)*1000,100,100.5,99.5,100,10,0,0,"1"] for i in range(1,251)]
    return dict(candles={SPOT:candles, SWAP:candles}, ticker=dict(last=100,ts=int(now*1000),
                vol24h=2880), funding=None, oi=None)


def summary(why):
    # Model can only select a pre-approved paraphrase of the rule explanation.
    choices = [why, {"现货与永续趋势一致，5分钟放量突破":"多周期向上，短线突破获量能确认",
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
    raw = demo(time.time()) if args.demo else snapshot()
    now = time.time()
    metrics, label, why = analyze(raw, now)
    fast = metrics[SPOT]["5m"]
    if args.ai:
        why = summary(why)
    stamp = datetime.fromtimestamp(now, timezone.utc).isoformat(timespec="seconds")
    funding = raw.get("funding")

    rate = f"{float(funding['fundingRate']):.4%}" if funding else "缺失"
    report = (f"{'【模拟】' if args.demo else ''}BTC/USDT · {label} · {stamp}\n"
              f"现价 {float(raw['ticker']['last']):,.2f}｜{why}\n"
              f"5分钟 RSI {fast['rsi']:.0f}｜量比 {fast['volume']:.2f}｜资金费率 {rate}\n"
              f"观察收盘突破 {fast['resistance']:,.2f}；跌破 {fast['support']:,.2f} 多头观察失效")
    folder = ROOT/"data"
    folder.mkdir(exist_ok=True)
    with sqlite3.connect(folder/("demo.sqlite" if args.demo else "btc.sqlite")) as db:
        db.execute("CREATE TABLE IF NOT EXISTS reports(ts TEXT, inputs TEXT, metrics TEXT, signal TEXT, report TEXT)")
        db.execute("INSERT INTO reports VALUES(?,?,?,?,?)",
                   (stamp,json.dumps(raw),json.dumps(metrics),label,report))
    print(report, flush=True)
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

