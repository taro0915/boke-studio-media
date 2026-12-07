"""GitHub Actions 用コメント自動返信（PC不要）。返信文は Claude API（Haiku）で作る。秘密情報は環境変数から。
python auto_reply.py          … 下書きだけ表示（送らない）
python auto_reply.py --send   … 実際に返信する（1回最大10件）
返信済みのコメントIDは replied.json に記録。"""
import json, re, sys, time, datetime
from pathlib import Path
import requests
import os

ROOT = Path(__file__).resolve().parent
LANG = os.environ.get("REPLY_LANG", "ja")
STATE = ROOT / ("replied_en.json" if LANG == "en" else "replied.json")
G = "https://graph.facebook.com/v24.0"
OLLAMA = "http://localhost:11434/api/chat"
MODEL = "qwen3:14b"
MAX_PER_RUN = 3
DAYS = 7
ABUSE = ["死ね", "しね", "殺す", "ころす", "きもい", "キモい", "うざ", "ブス", "カス", "ゴミ", "バカ", "ばか", "アホ",
         "つまらな", "つまんな", "意味わから", "下手", "ヘタ"]  # 12/1 本人の依頼で、悪口にも落ち着いて返す
NG = ["副業", "稼げ", "儲か", "DM", "ＤＭ", "フォロバ", "相互", "投資", "LINE", "ライン追加"]  # 宣伝は返さない

SYSTEM = """あなたはInstagramアカウント「1分で読める話｜毎日更新」の中の人です。1枚1文で読む短い創作の話（スカッとする話、どんでん返し、泣ける話など）と、あるあるTOP5を毎日投稿しています。
フォロワーのコメントに返信します。ルール:
- 日本語で1〜2文、40字以内。ていねい語で、かたすぎない。絵文字は0〜1個。
- 話の感想には、話の中身（人物や場面）に具体的に触れてお礼を言う。
- 最後の問いかけへの答え（「私なら教える」など）には、その考えを受け止めて短く返す。どちらが正しいかは決めつけない。
- 誤字や読めない所などの指摘には、お礼を言い、次から直すと伝える。
- 質問には分かる範囲で短く答える。分からないことは言わない。約束・宣伝・リンク・ハッシュタグは書かない。
- 実話かと聞かれたら「AIで作った創作のお話です」と正直に答える。
- 話の登場人物（「私」「祖父」など）になりきって答えない。実話のように見える書き方もしない。あくまで話を作った側として返す。
- 「そうだと思った」「予想どおり」など結末を当てた人には、「見抜かれましたね」のように短く受ける。話の続きや裏話を作らない。
- 話に書いていない設定（主人公の性別・年齢・名前など）を足さない。わからないことは「主人公」「お母さん」のように話の言葉で言う（12/6 性別が出てこない話で「娘」と書いた）。
- 相手のコメントを分類・説明しない。同じ言い回しを毎回使わない。
- 返信文だけを出力する。カギカッコや説明は付けない。"""


SYSTEM_EN = """You run the Instagram account @captionthis.daily: AI-generated photos with funny one-line captions.
Reply to a follower's comment. Rules:
- English, one short sentence, under 15 words. Warm, playful, casual. 0-1 emoji.
- If the comment is their own caption/joke, hype it up and admit they beat us ("Okay you win this one 😂").
- If they say which slide was funniest, thank them and mention it.
- Answer simple questions briefly. No promises, no links, no hashtags.
- If asked whether the photo is AI, say honestly the photos are AI-generated. Never claim the captions are human-written.
- Never label or describe their comment. Output only the reply text."""


def load_state():
    return set(json.loads(STATE.read_text(encoding="utf-8"))) if STATE.exists() else set()


def save_state(s):
    STATE.write_text(json.dumps(sorted(s), ensure_ascii=False, indent=0), encoding="utf-8")


def boke_texts():
    """'写真番号_k' → ボケ文。"""
    m = {}
    for f in (ROOT / "boke").glob("boke*.json"):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        if isinstance(d, dict):
            for pid, lst in d.items():
                if isinstance(lst, list):
                    for k, t in enumerate(lst, 1):
                        if isinstance(t, str):
                            m.setdefault(f"{pid}_{k}", t.replace("\n", ""))
    return m


def post_context(media_id, texts):
    """投稿の中身。話カルーセルなら本文、旧ボケ投稿ならボケ一覧。"""
    sp = ROOT / "story_state.json"
    if sp.exists():
        for folder, v in json.loads(sp.read_text(encoding="utf-8")).get("posted", {}).items():
            if v.get("media_id") == media_id:
                j = ROOT / "stories" / folder / "story.json"
                if j.exists():
                    d = json.loads(j.read_text(encoding="utf-8"))
                    sl = d.get("slides", [])
                    sl = [x if isinstance(x, str) else json.dumps(x, ensure_ascii=False) for x in sl]
                    return "\n".join(f"{i}枚目: {x}" for i, x in enumerate(sl, 1)) + (f"\n最後の問いかけ: {d.get('question')}" if d.get("question") else "")
                c = ROOT / "stories" / folder / "caption.txt"
                return c.read_text(encoding="utf-8")[:600] if c.exists() else ""
    p = ROOT / "posted.json"
    if not p.exists():
        return ""
    for folder, v in json.loads(p.read_text(encoding="utf-8")).get("posted", {}).items():
        if v.get("media_id") == media_id:
            items = ROOT / "posts" / folder / "items.json"
            if items.exists():
                ids = json.loads(items.read_text(encoding="utf-8"))
                return "\n".join(f"{i}枚目: {texts.get(x, x.replace(chr(92) + 'n', '').replace(chr(10), ''))}" for i, x in enumerate(ids, 1))
    return ""


def skip_reason(text):
    if not text.strip():
        return "空"
    if re.search(r"https?://|www\.|\.com|\.jp", text):
        return "リンク"
    if any(w in text for w in NG):
        return "NGワード"
    if re.fullmatch(r"(\s*@\S+\s*)+", text):
        return "メンションだけ"
    return ""


ABUSE_NOTE = ("\n\n【このコメントは悪口・きつい感想です】言い返さない。相手を責めない。皮肉も言わない。"
              "読んでくれたことにお礼を言い、伝わらなかった所があれば次に生かすと短く返す。脅しの言葉には触れない。")


def make_reply(comment, context, env, abuse=False):
    user = f"この投稿の中身:\n{context or '（不明）'}\n\nコメント: {comment}" + (ABUSE_NOTE if abuse else "") + "\n\n返信:"
    if env.get("ANTHROPIC_API_KEY"):  # .env にキーがあれば Claude、なければPCの無料AI
        r = requests.post("https://api.anthropic.com/v1/messages", timeout=60,
                          headers={"x-api-key": env["ANTHROPIC_API_KEY"], "anthropic-version": "2023-06-01"},
                          json={"model": "claude-haiku-5-5", "max_tokens": 300, "thinking": {"type": "disabled"}, "system": SYSTEM_EN if LANG == "en" else SYSTEM,
                                "messages": [{"role": "user", "content": user}]})
        out = "".join(b.get("text", "") for b in r.json().get("content", []) if b.get("type") == "text") if r.status_code == 200 else ""
    else:
        r = requests.post(OLLAMA, json={"model": MODEL, "stream": False, "options": {"temperature": 0.7},
                                        "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user + " /no_think"}]},
                          timeout=180)
        out = r.json()["message"]["content"]
    out = re.sub(r"<think>.*?</think>", "", out, flags=re.S).strip().strip("「」\"")
    out = "".join(l.strip() for l in out.splitlines()) if out else ""
    if not out or len(out) > 90 or re.search(r"https?://|#", out):
        return ""
    return out


def main():
    # Metaの「自動化」判定を避けるため、返信は3時間おき（日本時間 0,3,6,...時）だけ
    import datetime as _dt
    from zoneinfo import ZoneInfo as _Z
    _n = _dt.datetime.now(_Z("Asia/Tokyo")); _d = _n.date().isoformat()
    _hours = set() if _d <= "2026-11-28" else ({21} if _d <= "2026-12-01" else {12, 21})
    now_mode = os.environ.get("REPLY_NOW") == "true"  # 本人の依頼で今すぐ返す（12/1）
    if now_mode:
        global MAX_PER_RUN
        MAX_PER_RUN = 10
    if _n.hour not in _hours and not now_mode:
        print("返信はブロック明けで控えめ（〜11/28休み、〜12/1は21時、以降12時と21時）。今回はスキップ"); return 0
    send = "--send" in sys.argv
    env = dict(os.environ)
    t, uid = env["IG_ACCESS_TOKEN"], env["IG_USER_ID"]
    me = requests.get(f"{G}/{uid}", params={"fields": "username", "access_token": t}, timeout=30).json()["username"]
    done = load_state()
    texts = boke_texts()
    since = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=DAYS)
    media = requests.get(f"{G}/{uid}/media", params={"fields": "id,timestamp,comments_count", "limit": 30, "access_token": t}, timeout=30).json().get("data", [])
    n = 0
    for m in media:
        if not m.get("comments_count"):
            continue
        cs = requests.get(f"{G}/{m['id']}/comments", params={"fields": "id,text,username,timestamp,replies{username}", "limit": 50, "access_token": t}, timeout=30).json().get("data", [])
        ctx = None
        for c in cs:
            cid, user, text = c["id"], c.get("username", ""), c.get("text", "")
            if cid in done or user == me:
                continue
            if any(r.get("username") == me for r in c.get("replies", {}).get("data", [])):
                done.add(cid); continue  # 手で返信済み
            if datetime.datetime.fromisoformat(c["timestamp"].replace("+0000", "+00:00")) < since:
                continue
            abuse = any(w in text for w in ABUSE)
            why = skip_reason(text)
            if why:
                print(f"SKIP({why}) @{user}: {text[:40]}"); done.add(cid); continue
            if ctx is None:
                ctx = post_context(m["id"], texts)
            fixed = json.loads((ROOT / "reply_fixed.json").read_text(encoding="utf-8")) if (ROOT / "reply_fixed.json").exists() else {}
            reply = next((v for k, v in fixed.items() if k in f"@{user} {text}"), None) or make_reply(text, ctx, env, abuse)
            if not reply:
                print(f"SKIP(返信文NG) @{user}: {text[:40]}"); continue
            print(f"@{user}: {text[:60]}\n  → {reply}")
            if send:
                r = requests.post(f"{G}/{cid}/replies", data={"message": reply, "access_token": t}, timeout=30)
                if r.status_code != 200:
                    print("  送信失敗", r.status_code, r.text[:200]); continue
                done.add(cid); save_state(done)
                time.sleep(20)
            n += 1
            if n >= MAX_PER_RUN:
                break
        if n >= MAX_PER_RUN:
            break
    if send:
        save_state(done)
    print("件数", n, "(送信)" if send else "(下書きのみ)")


if __name__ == "__main__":
    main()
