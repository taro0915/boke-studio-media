"""ニュース用アカウント「朝7時の3分ニュース」：毎朝のニュース解説カルーセル（2026-12-14 本人OK）。

  python studio/news_cloud.py build            # 今朝の分を作る → studio/news/<日付>/
  python studio/news_cloud.py publish          # 7時台に投稿（NEWS_IG_USER_ID が無いときは何もしない）
  python studio/news_cloud.py build --force    # 時刻に関係なく作る（テスト）

決まり：政治・選挙・実名の事件や容疑者・芸能人のうわさは扱わない。数字は2つ以上の報道で確かめる。
記事の文章は写さず、すべて書き直す。各ページに出典と日付をのせる。
"""
import datetime, json, os, re, sys, time
import xml.etree.ElementTree as ET
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
import news_render as R  # noqa: E402

JST = ZoneInfo("Asia/Tokyo")
ROOT = Path(__file__).resolve().parent
OUT = ROOT / "news"
STATE = ROOT / "news_state.json"
REPO = os.environ.get("GITHUB_REPOSITORY", "taro0915/boke-studio-media")
RAW = f"https://raw.githubusercontent.com/{REPO}/main/studio/news"
API = "https://graph.facebook.com/v24.0"
POST_AT = (7, 0)          # 投稿は毎朝7:00
BUILD_HOURS = {5, 6}      # 5〜6時台に作る
WD = "月火水木金土日"

FEEDS = [
    "https://news.yahoo.co.jp/rss/topics/business.xml",
    "https://news.yahoo.co.jp/rss/topics/it.xml",
    "https://news.yahoo.co.jp/rss/topics/science.xml",
    "https://news.yahoo.co.jp/rss/topics/top-picks.xml",
    "https://news.google.com/rss/headlines/section/topic/BUSINESS?hl=ja&gl=JP&ceid=JP:ja",
    "https://news.google.com/rss/headlines/section/topic/TECHNOLOGY?hl=ja&gl=JP&ceid=JP:ja",
    "https://news.google.com/rss/headlines/section/topic/SCIENCE?hl=ja&gl=JP&ceid=JP:ja",
]

RULES = """【扱わないもの（絶対）】
・政治、選挙、政党、政治家の発言、法案の賛否、外交・軍事の対立
・実名の事件、容疑者・被告・被害者、事故の犠牲者の個人の話
・芸能人・スポーツ選手・有名人のうわさや私生活、ドラマ・アニメ・映画の宣伝
・宗教、病気の個人の話、まだ確かめられていない情報
【選ぶもの】
・お金（為替、物価、給料、税金・保険の制度変更、金利）
・くらし（値上げ、サービス開始・終了、交通、新しい決まり）
・天気・災害への備え、科学・技術・ITの新しい動き
・読んだ人が「自分に関係ある」「人に教えたい」と思えるもの"""


def now():
    return datetime.datetime.now(JST)


def log(*a):
    print(now().strftime("%H:%M:%S"), *a, flush=True)


def load_state():
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:
        return {"posted": {}, "pending": None}


def save_state(st):
    STATE.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")


# ---------- Claude ----------
import spend  # noqa: E402  12/31 月の使用額を記録

USAGE = {}  # モデルごとのトークン数と検索回数（費用の確認用、12/14）


def claude(prompt, model="claude-sonnet-5-5", search=0, max_tokens=32000):
    """JSONを返させる。search>0 ならウェブ検索をその回数まで使わせる。"""
    msgs = [{"role": "user", "content": prompt}]
    body = {"model": model, "max_tokens": max_tokens, "messages": msgs}
    if search:
        body["tools"] = [{"type": "web_search_20250305", "name": "web_search", "max_uses": search,
                          "user_location": {"type": "approximate", "country": "JP", "timezone": "Asia/Tokyo"}}]
    for _ in range(4):
        r = requests.post("https://api.anthropic.com/v1/messages", timeout=600, json=body,
                          headers={"x-api-key": os.environ["ANTHROPIC_API_KEY"], "anthropic-version": "2023-06-01"})
        if r.status_code != 200:
            log("APIエラー", r.status_code, r.text[:300]); time.sleep(10); continue
        j = r.json()
        u, m = j.get("usage", {}), USAGE.setdefault(model, {"in": 0, "out": 0, "search": 0})
        m["in"] += u.get("input_tokens", 0) + u.get("cache_read_input_tokens", 0) + u.get("cache_creation_input_tokens", 0)
        m["out"] += u.get("output_tokens", 0)
        m["search"] += (u.get("server_tool_use") or {}).get("web_search_requests", 0)
        spend.add(model, u.get("input_tokens", 0) + u.get("cache_read_input_tokens", 0) + u.get("cache_creation_input_tokens", 0), u.get("output_tokens", 0), (u.get("server_tool_use") or {}).get("web_search_requests", 0))
        if j.get("stop_reason") == "pause_turn":  # 検索の途中で止まったら続きを頼む
            msgs.append({"role": "assistant", "content": j["content"]}); continue
        txt = "".join(c.get("text", "") for c in j["content"] if c.get("type") == "text")
        m = re.search(r"\{.*\}", txt, re.S)
        if m:
            try:
                return json.loads(m.group(0))
            except json.JSONDecodeError:
                pass
        log("応答が不正", j.get("stop_reason"), txt[-300:])
        time.sleep(5)
    return None


# ---------- ニュースを集める ----------
def headlines():
    seen, out = set(), []
    for u in FEEDS:
        try:
            x = ET.fromstring(requests.get(u, timeout=30, headers={"User-Agent": "Mozilla/5.0"}).content)
        except Exception as e:
            log("RSS取得失敗", u, e); continue
        for it in x.iter("item"):
            t = (it.findtext("title") or "").strip()
            t = re.sub(r"\s+-\s+[^-]+$", "", t) if "google" in u else t  # Googleは「 - 媒体名」を外す
            d = it.findtext("pubDate") or ""
            if t and t not in seen:
                seen.add(t); out.append(f"{t}（{d[5:16]}）")
    log("見出し", len(out), "件")
    return out[:150]


def pick(heads, recent):
    p = f"""あなたは毎朝7時にInstagramで「朝7時の3分ニュース」を出す編集者です。
読者は通勤前の20〜50代の会社員・主婦。今日出す3本を、下の見出しから選んでください。

{RULES}

【選び方】
・3本は分野をばらす（例：お金・くらし・天気/科学）。同じ話題の続報は前の投稿と重ならない新しい事実があるときだけ。
・速さで大手には勝てないので、「なぜ」「自分にどう関係？」まで説明できる話題を選ぶ。
・直近に出した話題（重複させない）：
{recent or "（なし）"}

【見出し一覧】
""" + "\n".join("・" + h for h in heads) + """

JSONだけで答える：{"items":[{"tag":"お金|くらし|天気|科学|IT|仕事 のどれか","topic":"調べる話題（検索に使う）","why_pick":"選んだ理由"}, ×3]}"""
    j = claude(p, model="claude-opus-5-5")
    return (j or {}).get("items", [])[:3]


def write_item(it, today):
    p = f"""次の話題について、ウェブ検索で事実を確かめてから、Instagramのニュース解説1ページ分を書いてください。
話題：{it['topic']}（分類：{it['tag']}）
今日は{today}です。

{RULES}

【調べ方】
・2つ以上の報道機関・公的機関の記事で確かめる。数字・日付・固有名詞は記事どおりに。食い違ったら控えめな方か、確かめられた方だけ書く。
・確かめられないことは書かない。予想は「〜の見通し」「〜とされています」とはっきり分ける。
【書き方】
・記事の文章を写さない。すべて自分の言葉で、中学生にもわかる言葉で。です・ます調。
・title：2行。各行13文字以内。改行は\\nで。数字を1つ入れる。
・what：何があったか。90〜120文字。
・why：くらしへの影響と、読者が今日できることを1つ。50〜70文字。
・src：出典の媒体名と日付（例：共同通信（12/10）、NHK（12/11））。2つまで。
・urls：確かめた記事のURL（2つ以上）。
政治・実名の事件などに当たると分かったら {{"skip":true,"reason":"..."}} とだけ返す。

JSONだけで答える：{{"tag":"{it['tag']}","title":"..","what":"..","why":"..","src":"..","urls":["..",".."]}}"""
    return claude(p, model="claude-sonnet-5-5", search=5)


def check(items, today):
    p = f"""あなたはニュース解説の最終チェック係です。今日は{today}。下の3本を確かめてください。
{RULES}
【見ること】
1. 扱わないものに当たっていないか（当たれば drop）
2. 文の中の数字・日付の矛盾、言い過ぎ、断定しすぎ（直して返す）
3. 文字数：title は各行13文字以内の2行、what 90〜120文字、why 50〜70文字（はみ出したら縮める）
4. 記事の言い回しをそのまま写したように見える文（言い換える）
JSONだけで答える：{{"items":[{{"tag":..,"title":..,"what":..,"why":..,"src":..,"urls":[..],"drop":false,"note":"直した点"}}]}}

""" + json.dumps(items, ensure_ascii=False, indent=1)
    j = claude(p, model="claude-opus-5-5")
    return [x for x in (j or {}).get("items", []) if not x.get("drop")]


def caption(items, date):
    lines = [f"【朝7時の3分ニュース】{date}", ""]
    for i, x in enumerate(items, 1):
        lines.append(f"{i}. " + x["title"].replace("\n", " "))
    lines += ["", "毎朝7時に、くらしに関係するニュースを3本だけ。",
              "政治の言い合いはしません。数字と出典は必ずのせます。", "",
              "▼出典"]
    for x in items:
        lines.append("・" + x["src"])
    lines += ["", "#ニュース #経済ニュース #朝活 #3分ニュース #値上げ #家計"]
    return "\n".join(lines)


def build(force=False):
    t = now()
    if not force and t.hour not in BUILD_HOURS:
        log("作る時間ではありません"); return 0
    key = t.strftime("%Y-%m-%d")
    st = load_state()
    if key in st["posted"] or (st.get("pending") or {}).get("dir") == key:
        log("今日の分は作成済み"); return 0
    today = f"{t.month}月{t.day}日（{WD[t.weekday()]}）"
    recent = "\n".join("・" + s for k in list(st["posted"])[-7:] for s in st["posted"][k].get("titles", []))
    chosen = pick(headlines(), recent)
    log("選んだ話題", [c.get("topic") for c in chosen])
    items = []
    for c in chosen:
        w = write_item(c, today)
        if not w or w.get("skip"):
            log("書けず/除外", c.get("topic"), (w or {}).get("reason")); continue
        items.append(w)
    if len(items) < 3:
        log("3本そろわず（", len(items), "本）。今日は作りません"); log("使った量:", json.dumps(USAGE, ensure_ascii=False)); return 1
    items = check(items, today)
    if len(items) < 3:
        log("チェックで落ちて3本そろわず。今日は作りません"); return 1
    d = OUT / key
    d.mkdir(parents=True, exist_ok=True)
    date = f"{t.month}/{t.day}（{WD[t.weekday()]}）"
    R.cover(date, [(x["tag"], x["title"]) for x in items], str(d / "1.jpg"))
    for i, x in enumerate(items, 1):
        R.story(date, i, x["tag"], x["title"], x["what"], x["why"], x["src"], str(d / f"{i + 1}.jpg"))
    R.ending(date, str(d / "5.jpg"))
    (d / "data.json").write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
    (d / "caption.txt").write_text(caption(items, date), encoding="utf-8")
    st["pending"] = {"dir": key, "titles": [x["title"].replace("\n", " ") for x in items]}
    save_state(st)
    log("作成:", key)
    log("使った量:", json.dumps(USAGE, ensure_ascii=False))
    return 0


# ---------- 投稿 ----------
def api(method, path, tok, **params):
    params["access_token"] = tok
    r = requests.request(method, f"{API}/{path}", params=params, timeout=60)
    j = r.json()
    if "error" in j:
        raise RuntimeError(json.dumps(j["error"], ensure_ascii=False))
    return j


def wait_ready(cid, tok):
    for _ in range(40):
        s = api("GET", cid, tok, fields="status_code").get("status_code")
        if s == "FINISHED":
            return
        if s == "ERROR":
            raise RuntimeError(f"コンテナ失敗 {cid}")
        time.sleep(5)
    raise RuntimeError(f"コンテナが準備できません {cid}")


def publish():
    tok, uid = os.environ.get("NEWS_IG_ACCESS_TOKEN"), os.environ.get("NEWS_IG_USER_ID")
    if not tok or not uid:
        log("ニュース用アカウントがまだ設定されていません（作るだけ）"); return 0
    st = load_state()
    p = st.get("pending")
    if not p:
        log("pending なし"); return 0
    t = now()
    at = t.replace(hour=POST_AT[0], minute=POST_AT[1], second=0, microsecond=0)
    if not (at - datetime.timedelta(minutes=15) <= t < at + datetime.timedelta(minutes=120)) or p["dir"] != t.strftime("%Y-%m-%d"):
        log("投稿の時刻ではありません"); return 0
    d = OUT / p["dir"]
    urls = [f"{RAW}/{d.name}/{i}.jpg" for i in range(1, 6)]
    for u in urls:
        for _ in range(30):
            if requests.get(u, timeout=30).status_code == 200:
                break
            time.sleep(4)
        else:
            raise RuntimeError(f"画像URLが開けません: {u}")
    children = [api("POST", f"{uid}/media", tok, image_url=u, is_carousel_item="true")["id"] for u in urls]
    for c in children:
        wait_ready(c, tok)
    parent = api("POST", f"{uid}/media", tok, media_type="CAROUSEL", children=",".join(children),
                 caption=(d / "caption.txt").read_text(encoding="utf-8"))["id"]
    wait_ready(parent, tok)
    mid = api("POST", f"{uid}/media_publish", tok, creation_id=parent)["id"]
    link = api("GET", mid, tok, fields="permalink").get("permalink", "")
    st["posted"][p["dir"]] = {"time": t.isoformat(timespec="seconds"), "media_id": mid, "permalink": link, "titles": p["titles"]}
    st["pending"] = None
    save_state(st)
    log("投稿完了:", link)
    return 0


if __name__ == "__main__":
    if sys.argv[1] == "build":
        sys.exit(build(force="--force" in sys.argv))
    sys.exit(publish())
