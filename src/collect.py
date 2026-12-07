"""① 수집: 요인별 검색어로 Google News RSS·GDELT에서 기준일 이후 기사를 모은다.

API 키가 필요 없는 공개 피드만 사용한다. DRY_RUN=1 이면 tests/sample_items.json 을 쓴다.
"""
import time
from urllib.parse import quote_plus

import feedparser
import requests

from common import DRY_RUN, ROOT, domain_of, load_json, parse_date

UA = {"User-Agent": "Mozilla/5.0 (newbiz-monitor; academic project)"}


def google_news(query, since, lang="en"):
    hl, gl, ceid = ("ko", "KR", "KR:ko") if lang == "ko" else ("en-US", "US", "US:en")
    url = (f"https://news.google.com/rss/search?q={quote_plus(query + ' after:' + since)}"
           f"&hl={hl}&gl={gl}&ceid={ceid}")
    try:  # feedparser 자체에는 시간 제한이 없어, requests로 받아서(20초 제한) 넘긴다
        r = requests.get(url, headers=UA, timeout=20)
        feed = feedparser.parse(r.content if r.ok else b"")
    except requests.RequestException:
        return []
    out = []
    for e in feed.entries[:15]:
        src = getattr(e, "source", {}) or {}
        out.append({
            "title": e.get("title", ""),
            "url": e.get("link", ""),
            "date": parse_date(e.get("published", "")),
            # Google News 링크는 리다이렉트이므로 원 매체 도메인은 source.href 로 판단
            "domain": domain_of(src.get("href", "")) or domain_of(e.get("link", "")),
            "snippet": e.get("summary", "")[:400],
            "via": "google_news",
        })
    return out


def gdelt(query, since):
    start = since.replace("-", "") + "000000"
    url = ("https://api.gdeltproject.org/api/v2/doc/doc?mode=artlist&format=json&maxrecords=15"
           f"&sort=datedesc&startdatetime={start}&query={quote_plus(query)}")
    try:
        r = requests.get(url, headers=UA, timeout=20)
        arts = r.json().get("articles", []) if r.ok and r.text.strip().startswith("{") else []
    except (requests.RequestException, ValueError):
        arts = []
    return [{
        "title": a.get("title", ""), "url": a.get("url", ""), "date": parse_date(a.get("seendate", "")),
        "domain": domain_of(a.get("url", "")), "snippet": "", "via": "gdelt",
    } for a in arts]


def collect(cfg, since):
    if DRY_RUN:
        return load_json(ROOT / "tests" / "sample_items.json")
    result = {}
    for f in cfg["pest"]:
        items = []
        for q in f["queries"]:
            if q.startswith("ko:"):  # 한국어 기사는 한국판 구글뉴스에서만 찾는다
                items += google_news(q[3:], since, lang="ko")
            else:
                items += google_news(q, since)
                items += gdelt(q, since)
            time.sleep(1)
        seen, uniq = set(), []
        for it in items:
            key = it["title"].lower()[:80]
            if it["url"] and key not in seen and (not it["date"] or it["date"] >= since):
                seen.add(key)
                uniq.append(it)
        result[f["id"]] = uniq[:20]
        print(f"[collect] {f['id']} {f['name']}: {len(uniq)}건", flush=True)
    return result
