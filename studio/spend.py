"""Claude API の月ごとの使用額を記録する（2026-12-31 本人OK）。

12月は月の上限100ドルに当たり、12/29〜1/1朝まで投稿が止まった。
自腹は切らない方針なので、上限は100ドルのまま、この記録で使いすぎを防ぐ。
月の合計が GUARD_USD を超えたら、話（高い）は作らず、写真投稿（安い）だけにする。
値段は1Mトークンあたりのドル。Sonnet/Haiku は推測値なので、Console の請求額と月に1回くらべること。
"""
import atexit, datetime, json
from pathlib import Path
from zoneinfo import ZoneInfo

FILE = Path(__file__).resolve().parent / "spend.json"
GUARD_USD = 90.0
PRICE = {"opus": (4.0, 20.0), "sonnet": (3.0, 15.0), "haiku": (1.0, 5.0)}
SEARCH_USD = 0.01  # web検索1回
_run = {"usd": 0.0}


def _month():
    return datetime.datetime.now(ZoneInfo("Asia/Tokyo")).strftime("%Y-%m")


def add(model, tin, tout, search=0):
    p = next((v for k, v in PRICE.items() if k in model), PRICE["opus"])
    _run["usd"] += (tin or 0) / 1e6 * p[0] + (tout or 0) / 1e6 * p[1] + search * SEARCH_USD


def _load():
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def month_total():
    return _load().get(_month(), 0.0) + _run["usd"]


def over():
    return month_total() >= GUARD_USD


@atexit.register
def _save():
    if _run["usd"] <= 0:
        return
    d = _load()
    d[_month()] = round(d.get(_month(), 0.0) + _run["usd"], 4)
    FILE.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"今回の費用 約{_run['usd']:.2f}ドル／今月の合計 約{d[_month()]:.2f}ドル（{GUARD_USD:.0f}ドルで話を止める）", flush=True)
