#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
네이버 뉴스 키워드 모니터링 → 텔레그램 알림 봇
"""

import os
import re
import sys
import json
import html
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone, timedelta

KEYWORDS = [k.strip() for k in os.environ.get("KEYWORDS", "버거킹,팀홀튼").split(",") if k.strip()]
DISPLAY = min(int(os.environ.get("DISPLAY", "30")), 100)
MAX_SEEN = 1500
STATE_PATH = os.environ.get("STATE_PATH", "state/seen.json")
STARTUP_NOTICE = os.environ.get("STARTUP_NOTICE", "1") == "1"

NAVER_ID = os.environ["NAVER_CLIENT_ID"]
NAVER_SECRET = os.environ["NAVER_CLIENT_SECRET"]
TG_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
TG_CHAT = os.environ["TELEGRAM_CHAT_ID"]

KST = timezone(timedelta(hours=9))


def clean(text):
    text = re.sub(r"</?b>", "", text or "")
    return html.unescape(text).strip()


def article_id(item):
    return item.get("originallink") or item.get("link") or item.get("title", "")


def parse_pubdate(s):
    try:
        return datetime.strptime(s, "%a, %d %b %Y %H:%M:%S %z").astimezone(KST)
    except Exception:
        return None


def naver_news(query):
    url = "https://openapi.naver.com/v1/search/news.json?" + urllib.parse.urlencode(
        {"query": query, "display": DISPLAY, "sort": "date"}
    )
    req = urllib.request.Request(url)
    req.add_header("X-Naver-Client-Id", NAVER_ID)
    req.add_header("X-Naver-Client-Secret", NAVER_SECRET)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.load(resp).get("items", [])


def tg_send(text):
    url = f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage"
    payload = urllib.parse.urlencode({
        "chat_id": TG_CHAT,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": "false",
    }).encode()
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data=payload), timeout=20) as resp:
                json.load(resp)
            return True
        except Exception as e:
            if attempt == 2:
                print(f"[텔레그램 발송 실패] {e}", file=sys.stderr)
                return False
            time.sleep(2)
    return False


def load_seen():
    try:
        with open(STATE_PATH, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return None
    except Exception as e:
        print(f"[상태 파일 읽기 실패, 새로 시작] {e}", file=sys.stderr)
        return None


def save_seen(seen_list):
    os.makedirs(os.path.dirname(STATE_PATH) or ".", exist_ok=True)
    with open(STATE_PATH, "w", encoding="utf-8") as f:
        json.dump(seen_list, f, ensure_ascii=False)


def build_message(keyword, item):
    title = clean(item.get("title", "(제목 없음)"))
    link = item.get("originallink") or item.get("link") or ""
    dt = parse_pubdate(item.get("pubDate", ""))
    when = dt.strftime("%m/%d %H:%M") if dt else ""
    desc = clean(item.get("description", ""))
    if len(desc) > 120:
        desc = desc[:120] + "…"
    return (
        f"🔔 <b>[{html.escape(keyword)}]</b> 새 기사\n\n"
        f"<b>{html.escape(title)}</b>\n"
        f"{html.escape(desc)}\n\n"
        f"🕐 {when}\n"
        f"{html.escape(link)}"
    )


def main():
    prev = load_seen()
    first_run = prev is None
    seen_list = prev or []
    seen = set(seen_list)

    collected = {}
    order = []
    for kw in KEYWORDS:
        try:
            items = naver_news(kw)
        except Exception as e:
            print(f"[네이버 검색 실패: {kw}] {e}", file=sys.stderr)
            continue
        for it in items:
            aid = article_id(it)
            if aid and aid not in collected:
                collected[aid] = (it, kw)
                order.append(aid)

    if first_run:
        save_seen(order[:MAX_SEEN])
        if STARTUP_NOTICE:
            tg_send(
                "✅ <b>네이버 뉴스 모니터링 봇 시작</b>\n"
                f"감시 키워드: {', '.join(KEYWORDS)}\n"
                "지금부터 새로 올라오는 기사만 알려드릴게요."
            )
        print(f"첫 실행 완료 — 기준선 {len(order)}건 기록.")
        return

    new_ids = [aid for aid in order if aid not in seen]
    new_ids.sort(key=lambda aid: parse_pubdate(collected[aid][0].get("pubDate", ""))
                 or datetime.min.replace(tzinfo=KST))

    newly_sent = []
    for aid in new_ids:
        it, kw = collected[aid]
        if tg_send(build_message(kw, it)):
            newly_sent.append(aid)
        time.sleep(0.4)

    seen_list = (seen_list + newly_sent)[-MAX_SEEN:]
    save_seen(seen_list)
    print(f"완료 — 새 기사 {len(new_ids)}건 중 {len(newly_sent)}건 발송.")


if __name__ == "__main__":
    main()
