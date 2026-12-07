"""원문 열기: 구글뉴스 경유 주소를 원래 기사 주소로 풀고, 본문 텍스트와 게시일을 가져온다.

검증 단계의 두 가지 확인에 쓴다.
- 숫자 대조: AI가 인용한 수치가 원문에 실제로 있는가
- 날짜 확인: 원문 게시일이 기준일보다 앞선(재노출된 옛 기사) 것인가
같은 실행 안에서는 결과를 캐시해, 한 기사를 두 번 열지 않는다.
"""
import json
import re

import requests

from common import DRY_RUN, domain_of, parse_date

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"}
MAX_DECODE = 80  # 한 번 실행에서 풀어볼 구글뉴스 주소 수의 상한(속도·차단 방지)
_resolved, _pages, _count = {}, {}, [0]


def resolve(url):
    """구글뉴스 주소면 원래 기사 주소로 바꾼다. 실패하면 None."""
    if "news.google.com" not in url:
        return url
    if url in _resolved:
        return _resolved[url]
    out = None
    if _count[0] < MAX_DECODE and not DRY_RUN:
        _count[0] += 1
        try:
            from googlenewsdecoder import gnewsdecoder
            r = gnewsdecoder(url, interval=1, timeout=15)
            if r.get("success") or r.get("status"):
                out = r.get("decoded_url")
        except Exception:  # 패키지가 없거나 구글 쪽 형식이 바뀌면 조용히 포기
            out = None
    _resolved[url] = out
    return out


_DATE_PATTERNS = [
    r'property=["\']article:published_time["\'][^>]*content=["\']([^"\']+)',
    r'content=["\']([^"\']+)["\'][^>]*property=["\']article:published_time',
    r'name=["\'](?:pubdate|publishdate|date|parsely-pub-date|sailthru.date)["\'][^>]*content=["\']([^"\']+)',
    r'"datePublished"\s*:\s*"([^"]+)"',
    r'<time[^>]*datetime=["\']([^"\']+)',
]


def fetch(url):
    """원래 기사의 (주소, 본문 텍스트, 게시일 YYYY-MM-DD 또는 '') 를 돌려준다. 열지 못하면 None."""
    real = resolve(url)
    if not real:
        return None
    if real in _pages:
        return _pages[real]
    page = None
    try:
        r = requests.get(real, timeout=15, headers=UA)
        if r.ok and "html" in r.headers.get("content-type", "html"):
            html = r.text
            date = ""
            for p in _DATE_PATTERNS:
                m = re.search(p, html, re.I)
                if m:
                    date = parse_date(m.group(1)[:10]) or parse_date(m.group(1))
                    if date:
                        break
            text = re.sub(r"<script.*?</script>|<style.*?</style>", " ", html, flags=re.S | re.I)
            text = re.sub(r"<[^>]+>", " ", text)
            page = {"url": real, "domain": domain_of(real), "text": text, "date": date}
    except requests.RequestException:
        page = None
    _pages[real] = page
    return page


def _norm(s):
    return re.sub(r"[\s,]", "", (s or "").lower())


def number_found(number, text_norm):
    """'$22.0 billion' 같은 수치가 원문에 있는가. 문자열 그대로, 안 되면 숫자 부분으로 찾는다."""
    n = _norm(number)
    if n and n in text_norm:
        return True
    digits = re.findall(r"\d+(?:\.\d+)?", number or "")
    return bool(digits) and all(d in text_norm for d in digits)


if __name__ == "__main__":  # 수동 점검용: python src/article.py <url>
    import sys
    p = fetch(sys.argv[1])
    print(json.dumps({k: (v[:300] if k == "text" else v) for k, v in (p or {}).items()}, ensure_ascii=False, indent=1))
