"""공통 유틸: 경로, JSON 입출력, 날짜, 도메인 신뢰도."""
import json
import os
import re
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config" / "baseline.json"
ROUNDS = ROOT / "data" / "rounds"
DOCS_DATA = ROOT / "docs" / "data"
REPORTS = ROOT / "reports"

DRY_RUN = os.environ.get("DRY_RUN", "0") == "1"


def load_json(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def save_json(p, obj):
    Path(p).parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


def today():
    return os.environ.get("ROUND_DATE") or date.today().isoformat()


def domain_of(url):
    host = urlparse(url).netloc.lower()
    return host[4:] if host.startswith("www.") else host


def tier_of(domain, cfg):
    """1 = 1차 출처(정부·기업·조사기관), 2 = 주요 언론, 3 = 기타."""
    d = cfg["domains"]
    if any(domain == t or domain.endswith("." + t) for t in d["tier1"]):
        return 1
    if any(domain == t or domain.endswith("." + t) for t in d["tier2"]):
        return 2
    return 3


def last_round():
    files = sorted(ROUNDS.glob("*.json"))
    return load_json(files[-1]) if files else None


def parse_date(s):
    for fmt in ("%a, %d %b %Y %H:%M:%S %Z", "%a, %d %b %Y %H:%M:%S %z", "%Y%m%dT%H%M%SZ", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt).date().isoformat()
        except (ValueError, TypeError):
            continue
    m = re.search(r"\d{4}-\d{2}-\d{2}", s or "")
    return m.group(0) if m else ""
