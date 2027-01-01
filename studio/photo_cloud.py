"""平日夜22:30の写真投稿（こわもて×一言、緊張と緩和）を全部クラウドで作る（2026-12-17 本人OK）。

  python studio/photo_cloud.py            # 今日の分を作って extra キュー（今日22:30）に入れる
  python studio/photo_cloud.py --force    # 平日・時刻に関係なく作る（テスト。キューには入れない）

写真：Cloudflare Workers AI の無料枠（FLUX）で、真正面・カメラ目線・バストアップのこわもて顔を5枚。
文　：Claude Sonnet（安い）で、題・副題・5人分の一言。ルールは studio/photo_craft.md。
費用：Claude は1日2〜3回（Sonnet＋Haikuの画像チェック）。写真は無料枠。
"""
import base64, datetime, io, json, os, re, sys, time
from pathlib import Path
from zoneinfo import ZoneInfo

import requests
import spend  # 12/31 月の使用額を記録
from PIL import Image, ImageDraw, ImageFont

JST = ZoneInfo("Asia/Tokyo")
ROOT = Path(__file__).resolve().parent
OUT = ROOT / "stories"
STATE = ROOT / "story_state.json"
CRAFT = (ROOT / "photo_craft.md").read_text(encoding="utf-8")
MODELS = ["flux-2-dev", "flux-2-klein-9b", "flux-2-klein-4b"]
W, H = 1080, 1350
FOOT = "1分で読める話｜毎日更新"


def now():
    return datetime.datetime.now(JST)


def log(*a):
    print(now().strftime("%H:%M:%S"), *a, flush=True)


# 2027-01-01 本人：祝日・年末年始は休みの人が多いので土日と同じ扱い（夜も話、写真投稿はなし）
HOLIDAYS = {"2027-01-01", "2027-01-02", "2027-01-03", "2027-01-11", "2027-02-11", "2027-02-23", "2027-03-22",
            "2027-04-29", "2027-05-03", "2027-05-04", "2027-05-05", "2027-07-19", "2027-08-11", "2027-09-20",
            "2027-09-23", "2027-10-11", "2027-11-03", "2027-11-23", "2027-12-29", "2027-12-30", "2027-12-31"}


def workday(t):
    return t.weekday() < 5 and t.date().isoformat() not in HOLIDAYS


# ---------- Claude ----------
def claude(content, model="claude-sonnet-5-5", max_tokens=16000):
    for _ in range(3):
        r = requests.post("https://api.anthropic.com/v1/messages", timeout=300,
                          headers={"x-api-key": os.environ["ANTHROPIC_API_KEY"], "anthropic-version": "2023-06-01"},
                          json={"model": model, "max_tokens": max_tokens, "messages": [{"role": "user", "content": content}]})
        if r.status_code == 200:
            j = r.json()
            log("使った量:", model, j.get("usage", {}).get("input_tokens"), j.get("usage", {}).get("output_tokens"))
            spend.add(model, j.get("usage", {}).get("input_tokens"), j.get("usage", {}).get("output_tokens"))
            txt = "".join(c.get("text", "") for c in j["content"] if c.get("type") == "text")
            m = re.search(r"\{.*\}", txt, re.S)
            if m:
                try:
                    return json.loads(m.group(0))
                except json.JSONDecodeError:
                    pass
        log("Claude応答が不正", r.status_code, r.text[:200])
        time.sleep(8)
    return None


PLAN = """あなたはInstagramアカウント「1分で読める話｜毎日更新」（フォロワー約5.6万人、30〜50代の会社員・主婦が多い）の担当です。
平日の夜22:30、仕事で疲れた人が字を読まなくても一瞬で笑える「写真に一言」のカルーセルを1本作ります。

【守るルール（本人の指示）】
{craft}

【形】
・表紙＋5人。5人それぞれ「こわもての顔写真」1枚に一言（2〜3行、1行16文字以内、改行は\\n）。
・シリーズは次のどれか1つ（直近と同じ題は避ける）：
  A「この人に、助けられました」（副題「見た目で判断して、ごめんなさい」）＝こわもてが意外な人助け。人助けの中身は文だけで。
  B「こんな大人になりたい」（副題を自分で）＝こわもての、意外にかわいい・まっとうな習慣。
  C「こんな○○は嫌だ」（○○は上司・先輩・店長・同僚など職場の人。副題を自分で）＝行動の「あるある」で笑わせる。見た目はからかわない。
・最後の一言は、オチとして一番強いものに。CTA（コメントを誘う一文）も作る（例「この中で一番やさしいのは何番？コメントで」）。
・一言は具体的に（場所・時間・数字・小道具）。説明くさい文、写真をそのまま説明する文はだめ。
・直近に出した題（重ねない）：{recent}

【写真の指示（英語）】
人物ごとに portrait（英語）を書く。必ず次を含める：
"photorealistic portrait photo, front view, looking straight at the camera, bust shot from chest up, hands not visible, stern intimidating face, plain blurred background, natural light, 35mm, no text, no letters, no logos, no brand names, no signs"
そこに人物の特徴（年齢30〜70代、性別、髪型、ひげ、服＝作業着・スーツ・革ジャン・割烹着など、背景の場所）を足す。
5人のうち4人以上は日本人にする（12/17 本人OK：読者が「職場にいそう」と感じるように）。日本人の人物は portrait に必ず "Japanese man" / "Japanese woman" と書き、背景も日本の職場・商店街・駅・団地など日本らしい場所にする。
5人は年齢・性別・服装をばらす。実在の人物・有名人・キャラクターに似せない。人種や国籍を笑いの材料にしない。

JSONだけで答える：
{{"series":"A|B|C","title":"表紙の題（12文字以内）","sub":"副題（20文字以内）","cta":"コメントを誘う一文（\\nで2行）",
 "people":[{{"portrait":"...","line":"一言"}}, ×5],"cover":0〜4のどれ（表紙に使う人。一番こわい顔）}}"""

QA = """This should be a photorealistic bust portrait for an Instagram post. Answer JSON only: {"ok":true|false,"issue":"..."}.
ok=false if ANY of these: not photorealistic (illustration/3D/cartoon), not facing the camera, more than one person, visible text/letters/logos/brand names,
distorted or extra facial features, hands visible and malformed, the face is not stern or intimidating, the person looks like a famous real person."""


# ---------- 写真 ----------
def cf_image(prompt, size=(1024, 1280)):
    last = None
    for model in list(MODELS):
        url = f"https://api.cloudflare.com/client/v4/accounts/{os.environ['CF_ACCOUNT_ID']}/ai/run/@cf/black-forest-labs/{model}"
        files = {"prompt": (None, prompt), "width": (None, str(size[0])), "height": (None, str(size[1]))}
        for _ in range(2):
            r = requests.post(url, files=files, headers={"Authorization": f"Bearer {os.environ['CF_API_TOKEN']}"}, timeout=240)
            if r.status_code == 200:
                MODELS[:] = [model] + [m for m in MODELS if m != model]
                return base64.b64decode(r.json()["result"]["image"])
            last = f"{model} {r.status_code} {r.text[:200]}"
            if r.status_code in (400, 404):
                break
            time.sleep(8)
        log("画像モデル切り替え:", last)
    raise RuntimeError(f"画像が作れません: {last}")


def qa(img):
    im = Image.open(io.BytesIO(img)).convert("RGB"); im.thumbnail((640, 640))
    b = io.BytesIO(); im.save(b, "JPEG", quality=85)
    d = claude([{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": base64.b64encode(b.getvalue()).decode()}},
                {"type": "text", "text": QA}], model="claude-haiku-5-5", max_tokens=4000)
    return (d or {}).get("ok", True), (d or {}).get("issue", "")


def portrait(prompt):
    best, fix = None, ""
    for t in range(3):
        img = cf_image(prompt + fix)
        ok, why = qa(img)
        log(f"  写真{t + 1}回目 {'OK' if ok else 'NG ' + why[:100]}")
        if ok:
            return img
        best, fix = img, f" IMPORTANT: avoid this problem: {why}"
    return best


# ---------- 描画（12/4〜の写真投稿と同じ見た目） ----------
def fnt(kind, size):
    names = {"S": ["NotoSansCJK-Black.ttc", "NotoSansCJK-Bold.ttc"], "B": ["NotoSerifCJK-Bold.ttc", "NotoSansCJK-Bold.ttc"]}[kind]
    for n in names:
        p = f"/usr/share/fonts/opentype/noto/{n}"
        if os.path.exists(p):
            return ImageFont.truetype(p, size, index=0)
    raise FileNotFoundError(names)


def center(d, y, txt, f, fill, stroke=0):
    for line in txt.split("\n"):
        w = d.textlength(line, font=f)
        d.text(((W - w) / 2, y), line, font=f, fill=fill, stroke_width=stroke, stroke_fill=(0, 0, 0))
        y += int(f.size * 1.35)
    return y


def footer(d):
    f = fnt("B", 30); w = d.textlength(FOOT, font=f)
    d.text(((W - w) / 2, H - 62), FOOT, font=f, fill=(200, 200, 200))


def load(b):
    im = Image.open(io.BytesIO(b)).convert("RGB")
    sw, sh = im.size  # 4:5 に合わせて中央を切り出す
    if sw / sh > W / H:
        nw = int(sh * W / H); im = im.crop(((sw - nw) // 2, 0, (sw - nw) // 2 + nw, sh))
    else:
        nh = int(sw * H / W); im = im.crop((0, 0, sw, nh))
    return im.resize((W, H), Image.LANCZOS)


def grad(im, start=0.55):
    g = Image.new("L", (1, H))
    for y in range(H):
        g.putpixel((0, y), int(max(0, (y - H * start) / (H * (1 - start))) ** 1.1 * 240))
    return Image.composite(Image.new("RGB", (W, H)), im, g.resize((W, H)))


def cover(b, title, sub):
    im = grad(load(b), 0.5); d = ImageDraw.Draw(im)
    fs = 112 if len(title) <= 9 else 80
    y = center(d, H - 470, title, fnt("S", fs), (255, 255, 255), stroke=5)
    center(d, y + 20, sub, fnt("S", 48), (255, 210, 0), stroke=2); footer(d); return im


def ph(b, t, lab, cta=None):
    im = grad(load(b)); d = ImageDraw.Draw(im); ft = fnt("S", 64)
    lines = t.count("\n") + 1
    y = H - 120 - lines * int(64 * 1.35) - (110 if cta else 0)
    y = center(d, y, t, ft, (255, 255, 255), stroke=3)
    if cta:
        center(d, y + 24, cta, fnt("S", 46), (255, 210, 0), stroke=2)
    n = fnt("S", 44); d.rounded_rectangle((40, 40, 40 + d.textlength("0/0", font=n) + 40, 110), 12, fill=(0, 0, 0))
    d.text((60, 46), lab, font=n, fill=(255, 210, 0))
    footer(d); return im


def main(force=False):
    t = now()
    if not force and not workday(t):
        log("土日は話の投稿なので作りません"); return 0
    key = f"{t:%Y-%m-%d}_2230_photo"
    st = json.loads(STATE.read_text(encoding="utf-8"))
    if not force and any(e.get("at", "").startswith(f"{t:%Y-%m-%d}T22:30") for e in st.get("extra", [])):
        log("今日の分は作成済み"); return 0
    recent = st.get("photo_titles", [])[-10:]
    plan = claude(PLAN.format(craft=CRAFT, recent="、".join(recent) or "（なし）"))
    if not plan or len(plan.get("people", [])) < 5:
        log("題が作れませんでした"); return 1
    log("題:", plan["title"], "/", plan["sub"])
    imgs = []
    for i, p in enumerate(plan["people"][:5], 1):
        log(f"写真 {i}/5:", p["line"].replace("\n", " "))
        imgs.append(portrait(p["portrait"]))
    cov = int(plan.get("cover", 0)) % 5
    lines = [p["line"] for p in plan["people"][:5]]
    order = [i for i in range(5) if i != cov] + [cov]  # 表紙の人を最後（オチ）に
    d = OUT / (key if not force else key + "_test")
    d.mkdir(parents=True, exist_ok=True)
    pages = [cover(imgs[cov], plan["title"], plan["sub"])]
    pages += [ph(imgs[i], lines[i], f"{k}/5", cta=plan["cta"] if k == 5 else None) for k, i in enumerate(order, 1)]
    for k, im in enumerate(pages, 1):
        im.save(d / f"{k}.jpg", quality=92)
    cap = f"{plan['title']}\n\n{plan['sub']}\n{plan['cta'].replace(chr(10), '')}\n\n#写真で一言 #あるある #笑える #1分で読める話"
    (d / "caption.txt").write_text(cap, encoding="utf-8")
    (d / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")
    if not force:
        st.setdefault("extra", []).append({"dir": key, "at": f"{t:%Y-%m-%d}T22:30", "kind": "iyada"})
        st.setdefault("photo_titles", []).append(plan["title"])
        STATE.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
    log("作成:", d.name)
    return 0


if __name__ == "__main__":
    sys.exit(main(force="--force" in sys.argv))
