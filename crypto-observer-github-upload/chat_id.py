"""List private chat IDs from recent incoming updates without sending messages."""
import os
from pathlib import Path

import requests
from dotenv import load_dotenv

if __name__ == "__main__":
    load_dotenv(Path(__file__).with_name(".env"))
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    if not token:
        raise SystemExit("请先在 .env 填写 TELEGRAM_BOT_TOKEN")
    try:
        response = requests.get("https://api.telegram.org/bot"+token+"/getUpdates",timeout=10)
        response.raise_for_status()
        for update in response.json()["result"]:
            chat = update.get("message",{}).get("chat",{})
            if chat.get("type") == "private":
                print(chat.get("username","私聊"), chat["id"])
    except (requests.RequestException, KeyError, ValueError):
        raise SystemExit("读取失败，请检查网络、token 及 webhook 设置") from None
