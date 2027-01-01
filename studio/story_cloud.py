"""@omoshiroibokete に1日1本「1枚1文で続きが気になる」創作の話カルーセルを出す。PC不要。
日ごとに「笑える話」と「ついてない話（不幸話）」を交互に。すべてフィクションで、そう明記する。

  python studio/story_cloud.py build     # 投稿枠(22時台)なら1本作る → studio/stories/<日付>/
  python studio/story_cloud.py publish   # pending を Instagram(IG) に投稿
  python studio/story_cloud.py build --force / publish --dry-run   # テスト用
"""
import datetime, json, os, re, sys, time
from pathlib import Path
from zoneinfo import ZoneInfo

import requests
from PIL import Image, ImageDraw, ImageFont

JST = ZoneInfo("Asia/Tokyo")
ROOT = Path(__file__).resolve().parent
OUT = ROOT / "stories"
STATE = ROOT / "story_state.json"
REPO = os.environ.get("GITHUB_REPOSITORY", "taro0915/boke-studio-media")
RAW = f"https://raw.githubusercontent.com/{REPO}/main/studio/stories"
API = "https://graph.facebook.com/v24.0"
SLOT_HOURS = [11, 22]  # 互換用（時のみ）
# 投稿の時刻（時, 分）。お昼は休憩前に読まれるよう11:30（2026-11-27 本人の希望）。
# Cloudflareのタイマーは毎時17分と47分に動くので、予定の15分前から投稿してよい（→11:17ごろ・22:17ごろ・7:17ごろ）
SLOTS2 = [(11, 30), (22, 30)]
SLOTS3 = [(7, 30), (11, 30), (22, 30)]
THREE_FROM = "2026-12-02"
# 前後編：水曜と日曜は、お昼に「前編」、夜に「後編」（フォローの理由を作る。2026-11-27 本人OK）
PART_FROM = "2099-01-01"  # 12/13 前後編はいったん止める（1日2本の間）
PART_WEEKDAYS = {2, 6}  # 月=0 … 水=2, 日=6
LESSONS = ""
PART_NOTE = ""  # 読者テストに渡す注意書き（前編は結末が出ないのが正しい）  # この日から朝7時台（通勤電車）を足して1日3本


# 12/2から1日4本：朝7:30＝TOP5(A)、お昼11:30＝話、夕方18:00＝TOP5(B)、夜22:30＝話（2026-12-01 本人の依頼）
SLOTS4 = [(7, 30), (11, 30), (18, 0), (22, 30)]
FOUR_FROM = "2026-12-02"
TWO_FROM = "2026-12-13"
STORY3_FROM = "2026-12-04"  # 朝7:30をTOP5から話に変える
EXTRA_DAYS = set()  # 12/3から写真の投稿は毎日15時の枠に移したので、土曜18時もTOP5を出す


# 2027-01-01 本人：祝日・年末年始は休みの人が多いので土日と同じ扱い（夜も話、写真投稿はなし）
HOLIDAYS = {"2027-01-01", "2027-01-02", "2027-01-03", "2027-01-11", "2027-02-11", "2027-02-23", "2027-03-22",
            "2027-04-29", "2027-05-03", "2027-05-04", "2027-05-05", "2027-07-19", "2027-08-11", "2027-09-20",
            "2027-09-23", "2027-10-11", "2027-11-03", "2027-11-23", "2027-12-29", "2027-12-30", "2027-12-31"}


def workday(t):
    return t.weekday() < 5 and t.date().isoformat() not in HOLIDAYS


def slots():
    base = now().replace(second=0, microsecond=0)
    d = now().date().isoformat()
    if d >= TWO_FROM:  # 2026-12-13 5本→2本（本数を増やしても合計は増えず、反応が薄まって全体が沈んだため）
        lst = [(7, 30), (22, 30)]
        # 12/17 本人：平日の夜は仕事で疲れて字を読まない（平日22時台の中央値0.9万 vs 土日1.8万・朝2万）。
        # 平日の夜は話を作らず、写真のボケ（extra キュー）を出す。費用も下がる
        if d >= "2026-12-17" and workday(now()):
            lst = [(7, 30)]
        if d == "2027-01-01":  # 1/1 本人：API上限で朝7:30が出なかったので、昼12:30に1本足す
            lst = [(7, 30), (12, 30), (22, 30)]
    elif d >= FOUR_FROM:
        lst = [x for x in SLOTS4 if not (x == (18, 0) and now().weekday() in EXTRA_DAYS)]
    else:
        lst = SLOTS3 if d >= THREE_FROM else SLOTS2
    return [base.replace(hour=h, minute=m) for h, m in lst]


def slot_hours():
    return [t.hour for t in slots()]
MIN_GAP_SEC = int(2.5 * 3600)  # 前の投稿から2.5時間あける（11/26 遅れて動いた回で90分後にもう1本出たため。12/1 写真の投稿を15時に足すため4→2.5時間）
W, H = 1080, 1350
BG, FG, SUB = (43, 43, 43), (236, 233, 226), (150, 147, 140)
SERIF = ["/usr/share/fonts/opentype/noto/NotoSerifCJK-Medium.ttc", "/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc"]

# ジャンルは日替わりで回し、2週間後に数字の良いものへ寄せる
KINDS = {
    "sukatto": "スカッとする話。威張っている人・ずるい人が、最後に自分のしたことの報いを受ける。主人公は声を荒げず、暴力・脅し・違法な仕返しはしない。現実にありそうな出来事だけで書く",
    "shuraba": "修羅場の話。結婚式・法事・同窓会・家族会議など人が集まる場で、隠されていた事実が明るみに出る",
    "donden": "どんでん返しの話。最後の1〜2枚で、1枚目の意味がまったく逆に見えるような真相が明かされる",
    "unlucky": "ついてない話。小さな不運が雪だるま式に重なり、最後は思わず笑うか、ちょっと救われるオチ",
    "naki": "じんわり泣ける話。不器用な家族（父・母・祖父母・夫婦）が、言葉にしなかった思いを最後に知る",
}
# 2026-12-05 データ：伸びた話（18.4万・7.2万・6.5万・4.1万）は全部「お金・裏切り・家族の秘密・職場の上下」が題材。
# 12/4のカレーパン（3.6千）・ゴミの義父（1万）のような身の回りの小さな題材は伸びない。題材の重さを必ず入れる
STAKES = ("。題材の条件：家族・夫婦の秘密や裏切り、職場の立場の逆転のどちらか。読者が1枚目で「え、なんで？」と1つの場面を思い浮かべられること。"
          "お金は入れてもよいが必須ではない（12/12 お金のトラブル必須は読後感が悪くシェアされなかった）。好きな食べ物・ゴミ出し・趣味のような、失うものが小さい題材は禁止")
# スカッとの「返し方」。毎回ちがう型を使い、同じ構成が続かないようにする（2026-11-26 似た話が続いたため）
TWISTS = [
    "相手が自慢していたものが、実は主人公のおかげで成り立っていたと、本人の口からばれる",
    "相手が主人公をはめようとした仕掛けに、相手自身が引っかかる",
    "主人公は何もしない。相手が調子に乗って自分で墓穴を掘り、まわりが勝手に気づく",
    "見下されていた主人公の『本当の立場』（店のオーナー、相手の親の恩人など）が、最後にさらっと明かされる",
    "主人公が残しておいた記録（メモ、写真、領収書、録音など合法なもの）が、いちばんいい場面で効く",
    "相手がいつも言っていたルールや口ぐせを、主人公がそのまま守っただけで相手が困る",
    "子どもや店員など、相手が一番なめていた人の素直な一言で、場の空気がひっくり返る",
    "主人公は仕返しをせず、相手を助ける。その結果、相手が一番恥ずかしい思いをする",
]

# スカッと系が一番伸びたので4分の3をスカッとにする（2026-11-25）。飽きないよう舞台は毎回変える
# 2026-11-30 データで見直し：スカッとは直近5本が平均約1.5万回に落ち、どんでん返し（15.8万）・泣ける（3万前後）が上。スカッとを減らす
# 2026-12-07 2週間レビュー：泣ける話は4本で中央値3.3万回・フォローも一番（母の手帳4.0万/F3、祖父の回覧板2.7万/F5）。スカッとは最近1〜2万回に落ちた → 泣ける話とどんでん返しを増やす
ROTATION = ["naki", "sukatto", "unlucky", "naki", "sukatto", "donden"]  # 12/28 12月の中央値：ついてない2.1万・スカッと1.5万・泣ける1.5万・どんでん返し0.7万 → どんでん返しを6本に1本へ
_OLD_ROTATION = ["naki", "donden", "naki", "donden", "sukatto", "naki"]  # 12/13 家族の秘密とお金（夫のスマホ18.6万・母の手帳4.2万）に寄せる

PROMPT = """あなたはInstagramで何十万回も読まれる「1枚1文の実話風ショートストーリー」の作家です。読者は日本の30〜60代。
今日のジャンル: {kind}

いちばん大事なこと:
- 2026-12-07 の2週間の数字でいちばん伸びた型：家族（母・父・夫・祖父）が隠していたお金や気持ちを、主人公が「物」（手帳・スマホ・通帳・缶・メモ帳）で見つける話。母の手帳4.0万回、夫のスマホ18.6万回、父のスマホのメモ帳3.7万回。主人公にも非があると、読者が自分の家族を思い出して刺さる
- 1枚目で「えっ、どういうこと？」と思わせる。結末そのものではなく、結末の"ありえない一場面"を先に見せる。
  良い例:「義母が結婚式のスピーチで読み上げたのは、私の通帳の残高だった。」「定年の日、私の机に置かれていたのは花束ではなく、20年前の私の辞表だった。」
  悪い例:「ついてない一日だった。」（何も気にならない）
- 1枚目から結末が予想できたら失敗。最後の2枚で、読者の予想を必ず一度裏切る。
- 具体的な数字・物・セリフ（「」）を入れて、場面が目に浮かぶようにする。説明より出来事。
- 各文の終わりは「だが」「その夜」「数日後」など、次をめくらずにいられない引きで切る。
- 最後の1枚は短く、強く。読後に誰かに話したくなる一文。

ルール:
- 完全な創作。実在の人物・会社・学校・事件・地名の特定につながる固有名詞は使わない。
- 禁止: 自殺・自傷、子どもへの暴力や虐待、性的な内容、病気や死の生々しい描写、差別、政治、宗教、犯罪の手口。
- 全部で9〜12枚。絵文字なし。前置きや情景描写は削り、2枚目でもう状況が動くこと（12/12 Googleの意見：13〜17枚は中だるみして途中で離脱される）。
- 文体は「大人が読む上質な短編小説」。読者は30〜60代の大人。子どもっぽい言い回しは禁止（2026-11-29 本人の指摘）:
  ・気持ちを「嬉しかった」「悔しかった」「スカッとした」と説明しない。しぐさ・物・沈黙・その場の音で見せる（例:「悔しかった」→「握った領収書が、手の中でくしゃりと鳴った。」）。
  ・文末を「〜た。」で揃えない。現在形、体言、セリフ、短い一語の文を混ぜて、リズムに緩急をつける。
  ・ひらがなばかりの幼い文にしない。新聞や小説に普通に出てくる言葉・漢字は使ってよい（常用漢字の範囲）。ただし専門用語、難読漢字、カタカナのビジネス語は使わない。
  ・「〜なのだ」「まさかの」「なんと」「〜という話」など、安っぽい煽り言葉は使わない。説明しすぎない。最後の一枚は余韻で終える。
- スマホで、電車の中やリビングでさっと読まれる。ひと目で意味がわかる文にする:
  ・1枚1文、40字以内。長くなるなら2枚に分ける。
  ・だれが何をしたかを毎回はっきり書く。「彼」「それ」など、指すものがわかりにくい言葉は避ける。
  ・登場人物は「私」「部長」「義母」「夫」のように役割で呼ぶ。名前は付けない。
  ・セリフは「」で短く。1枚に出来事は1つだけ。
- いちばん大事：初めて読む人が一度で話をわかること。
  ・時間は前から順に進める。時間を戻すのは「1枚目のひっかけ → 2枚目で『その○日前。』と戻る」の1回だけ。それ以外の回想は使わない。
  ・登場人物は3人まで（私＋相手役＋判定する人）。
  ・なぜ相手が負けたのか、仕組みを読者がはっきりわかるように、決め手の1枚の前後で「何が・なぜ効いたか」を1文で書く。ほのめかしや、わかる人だけわかるオチは禁止。
  ・最後の一言は、前に出てきた言葉をそのまま使い、読者がすぐ「あの言葉だ」とわかるようにする。
- 構成: 1枚目のひっかけ → 状況説明(2〜3枚) → 1回目の小さな意外 → 盛り上がり → 2回目の大きな意外 → 最後の一撃。中だるみの説明文は入れない。
- 最後の2〜3枚が一番大事（読者はここで「いいね」を押す）。読後に胸がざわつく・スカッとする・泣ける・吹き出す、のどれかを必ず起こす。
- 読者が「自分ならこうする」「これはひどい」と意見を言いたくなる、白黒つけにくい要素を1つ入れる（コメントを生むため）。
- 「これ、あの人に読ませたい」と誰かに送りたくなる話にする（シェアが一番広がる）。だれもが身近に1人は思い当たる人物（威張る上司、口うるさい義母、自慢ばかりのママ友など）を相手役にし、最後の一撃は、そのまま友だちに送れるくらい短く気持ちいいセリフにする。

JSONだけを返す: {{"slides": ["1枚目", "2枚目", ...], "question": "読者が一言で答えられる2択の問い（例: あなたなら、この嘘を夫に話す？話さない？／悪いのは夫？義母？）。12/28〜コメントを増やすため必ず2択", "tags": ["#ハッシュタグ", 5個]}}"""


def now():
    return datetime.datetime.now(JST)


def log(*a):
    print(now().strftime("%Y-%m-%d %H:%M:%S JST ") + " ".join(str(x) for x in a), flush=True)


def load_state():
    return json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {"posted": {}, "pending": None}


def save_state(s):
    STATE.write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")


def font(size):
    for p in SERIF:
        if Path(p).exists():
            return ImageFont.truetype(p, size, index=0)
    raise RuntimeError("日本語の明朝フォントがありません（fonts-noto-cjk を入れてください）")


def _phrases(text):
    try:
        import budoux
        parts = budoux.load_default_japanese_parser().parse(text)
    except Exception:
        parts = list(text)
    out = []
    for t in parts:
        if out and t and t[0] in "、。」！？）":
            out[-1] += t
        else:
            out.append(t)
    return out


def wrap_ja(draw, text, f, maxw):
    """読点・カギカッコの切れ目で優先して改行し、長い所だけ文節（BudouX）で折る。短すぎる行は前後とまとめる。"""
    W_ = lambda t: draw.textlength(t, font=f)
    clauses, cur = [], ""
    for ch in text:
        cur += ch
        if ch in "、。！？" or (ch == "」" and len(cur) > 6):
            clauses.append(cur)
            cur = ""
    if cur:
        clauses.append(cur)
    lines = []
    for c in clauses:
        if W_(c) <= maxw:
            lines.append(c)
            continue
        k = int(-(-W_(c) // maxw))
        target = W_(c) / k
        line = ""
        for ph in _phrases(c):
            if line and (W_(line + ph) > maxw or W_(line + ph) > target * 1.15):
                lines.append(line)
                line = ph
            else:
                line += ph
        if line:
            lines.append(line)
    # 短い行（6文字以下）は、収まるなら隣とまとめる
    changed = True
    while changed:
        changed = False
        for i, l in enumerate(lines):
            if len(l) <= 6 and len(lines) > 1:
                if i > 0 and W_(lines[i - 1] + l) <= maxw:
                    lines[i - 1] += l; del lines[i]; changed = True; break
                if i + 1 < len(lines) and W_(l + lines[i + 1]) <= maxw:
                    lines[i + 1] = l + lines[i + 1]; del lines[i]; changed = True; break
    # 行頭に閉じカッコや句読点が来ないようにする（12/3「」と思ってる」が行頭に来た）
    for i in range(1, len(lines)):
        while lines[i] and lines[i][0] in "」』）、。！？…ー":
            lines[i - 1] += lines[i][0]; lines[i] = lines[i][1:]
    return [l for l in lines if l]


TINT = {"sukatto": (38, 44, 54), "shuraba": (52, 36, 36), "donden": (40, 40, 48), "unlucky": (46, 44, 38), "naki": (43, 43, 43)}


YEL, WHT, BLK = (255, 214, 10), (240, 238, 232), (12, 12, 12)
HIL = re.compile(r"([0-9０-９][0-9０-９,，.]*[万億千百]?[円年歳人枚回件分時秒日%]*|[一二三四五六七八九十百千]+[万億]?[円年歳人枚回件分時秒日]+)")


def draw_hl(d, x, y, line, f, inq):
    """白い字で書き、数字と「」の中だけ黄色にする。inq＝前の行から「」の中が続いているか。"""
    buf, col = "", None
    def flush():
        nonlocal x, buf
        if buf:
            c = col or WHT
            d.text((x, y), buf, font=f, fill=c, stroke_width=1, stroke_fill=c)
            x += d.textlength(buf, font=f)
            buf = ""
    segs = []
    for part in HIL.split(line):
        if part:
            segs.append((part, bool(HIL.fullmatch(part))))
    for part, isnum in segs:
        for ch in part:
            if ch in "「『":
                inq = True
            c = YEL if (inq or isnum) else WHT
            if c != col:
                flush(); col = c
            buf += ch
            if ch in "」』":
                inq = False
    flush()
    return inq


def slide(text, foot=None, kind=None):
    im = Image.new("RGB", (W, H), TINT.get(kind, BG))
    d = ImageDraw.Draw(im)
    # 長い文（最後の問いかけなど）が上にはみ出して1行目が切れた（12/1 コメントで指摘）→ 入るまで字を小さくする
    for size in (62, 56, 50, 46, 42):
        f = font(size)
        lines = sum((wrap_ja(d, t, f, W - 260) for t in text.split("\n") if t), [])
        lh = int(size * 1.8)
        if len(lines) * lh <= 860:
            break
    y = 330 - (len(lines) - 3) * lh // 2 if len(lines) > 3 else 330
    y = max(140, y)
    for ln in lines:
        d.text(((W - d.textlength(ln, font=f)) / 2, y), ln, font=f, fill=FG)
        y += lh
    mark = font(30)
    m = "1分で読める話｜毎日更新"
    d.text(((W - d.textlength(m, font=mark)) / 2, H - 230), m, font=mark, fill=SUB)
    if foot:
        fs = font(28)
        d.text(((W - d.textlength(foot, font=fs)) / 2, H - 170), foot, font=fs, fill=SUB)
    return im


# 2026-12-06〜12-10 の黒地・大きい字（slide_black）は、閲覧が14.2万→2.5万に落ちた時期と重なるので 12/11 に元の灰色の本文に戻す
def slide_black(text, foot=None, kind=None):
    """2026-12-06 全ページを表紙と同じ黒地・太い大きな字に揃える。字は白、数字とセリフだけ黄色。"""
    im = Image.new("RGB", (W, H), BLK)
    d = ImageDraw.Draw(im)
    # 長い文（最後の問いかけなど）が上にはみ出して1行目が切れた（12/1 コメントで指摘）→ 入るまで字を小さくする
    for size in (80, 72, 64, 58, 52, 46, 42):
        f = font(size)
        lines = sum((wrap_ja(d, t, f, W - 200) if t else [""] for t in text.split("\n")), [])
        lines = [l for i, l in enumerate(lines) if l or (0 < i < len(lines) - 1)]
        lh = int(size * 1.55)
        if len(lines) * lh <= 820 and max(d.textlength(x, font=f) for x in lines if x) <= W - 120:
            break
    y = max(140, 380 + max(0, (760 - len(lines) * lh) // 2) - 60)
    inq = False
    for ln in lines:
        if ln:
            inq = draw_hl(d, (W - d.textlength(ln, font=f)) / 2, y, ln, f, inq)
        y += lh
    mark = font(30)
    m = "1分で読める話｜毎日更新"
    d.text(((W - d.textlength(m, font=mark)) / 2, H - 230), m, font=mark, fill=SUB)
    if foot:
        fs = font(28)
        d.text(((W - d.textlength(foot, font=fs)) / 2, H - 170), foot, font=fs, fill=SUB)
    return im

# 2026-12-05 一覧で全部同じ灰色に見えて埋もれる → 1枚目だけ黒地に大きな黄色の字。一覧のサムネ（中央3:4）に収まる位置に置く
COVER_LABEL = {"sukatto": "スカッとする話", "shuraba": "修羅場の話", "donden": "どんでん返しの話", "unlucky": "ついてない話",
               "naki": "泣ける話", "top5": "あるあるTOP5", "meisaku": "名作を、1分で。"}


MONEY = re.compile(r"([0-9０-９][0-9０-９,，]*(?:万|億|千)?円|[一二三四五六七八九十百千]+(?:万|億)?円|[0-9０-９][0-9０-９,，]*万|[一二三四五六七八九十百千]+万)")


def cover(text, foot=None, kind=None):
    im = Image.new("RGB", (W, H), (12, 12, 12))
    d = ImageDraw.Draw(im)
    for size in (96, 88, 80, 72, 64, 56):
        f = font(size)
        lines = sum((wrap_ja(d, t, f, W - 200) for t in text.split("\n") if t), [])
        lh = int(size * 1.45)
        if len(lines) <= 6 and len(lines) * lh <= 760 and max(d.textlength(x, font=f) for x in lines) <= W - 120:
            break
    lab = COVER_LABEL.get(kind)
    if lab:
        lf = font(40)
        tw = d.textlength(lab, font=lf)
        d.rounded_rectangle(((W - tw) / 2 - 28, 250, (W + tw) / 2 + 28, 322), radius=36, fill=(255, 210, 0))
        d.text(((W - tw) / 2, 259), lab, font=lf, fill=(20, 20, 20))
    y = 380 + max(0, (760 - len(lines) * lh) // 2) - 60
    for ln in lines:
        x = (W - d.textlength(ln, font=f)) / 2
        # 2026-12-09 表紙は黄色の字なので、金額だけ白（中のページは白い字なので、金額は黄色）
        for part in MONEY.split(ln):
            if not part:
                continue
            tw = d.textlength(part, font=f)
            if MONEY.fullmatch(part):
                d.text((x, y), part, font=f, fill=(255, 255, 255), stroke_width=2, stroke_fill=(255, 255, 255))
            else:
                d.text((x, y), part, font=f, fill=(255, 214, 10), stroke_width=2, stroke_fill=(255, 214, 10))
            x += tw
        y += lh
    mark = font(30)
    m = "1分で読める話｜毎日更新"
    d.text(((W - d.textlength(m, font=mark)) / 2, H - 230), m, font=mark, fill=SUB)
    if foot:
        fs = font(28)
        d.text(((W - d.textlength(foot, font=fs)) / 2, H - 170), foot, font=fs, fill=SUB)
    return im


CRITIC = """あなたはInstagramの編集長です。次の{n}本の下書き（1枚1文のカルーセル用の創作話）を厳しく採点してください。
採点軸（各10点）: 文章が大人向けの小説として上質か（子どもっぽい・説明くさい文は減点）/ 1枚目で指が止まるか / 1枚目から結末が予想できないか（予想できたら0点） / 13枚以上あっても途中でダレないか / 最後の2〜3枚の感情の強さ（いいねを押したくなるか） / 読者が意見を言いたくなる要素があるか（コメント） / 「あの人に読ませたい」と友だちに送りたくなるか（シェア）。
いちばん点の高い1本を選び、弱い文だけを書き直して完成版にしてください。条件は元と同じ（1枚1文・40字以内・9〜12枚・創作・禁止事項を守る・絵文字なし）。
仕上げとして全文を読み直し、スマホでひと目で読めるか（難解な言葉・長い文・だれのことかわからない文がないか）を直し、子どもっぽい言い回し・気持ちの説明・「〜た。」の連続・安っぽい煽りがあれば大人の小説の文に直し、さらに「人が書いた日本語」になっているか確認する（2026-11-30）：
声に出して読んで作文やパンフレットのように聞こえる文、「まさか」「なんと」「驚くべきことに」などの大げさな言葉、同じ文型・同じ長さの文の連続、体言止めの連続、なんでも3つ並べる癖、最後に話の要約や教訓を言い直す文があれば直す。数字・物・場所は具体的に。言い終わったらそこで終える。誤字脱字・不自然な日本語・話の矛盾をゼロにしてください。
下書き:
{drafts}
JSONだけを返す: {{"scores": [各下書きの合計点], "slides": [...], "question": "...", "tags": [5個]}}"""


import spend  # noqa: E402  12/31 月の使用額を記録（上限100ドルに当たって止まったため）

JUDGE_MODEL = "claude-sonnet-5-5"  # 12/31 採点・点検だけSonnetに（書く部分はOpusのまま。費用を月100ドルに収めるため）

USAGE = {}  # モデルごとのトークン数（費用の確認用、12/14）


def _log_usage():
    if USAGE:
        log("使った量:", json.dumps(USAGE, ensure_ascii=False))


import atexit  # noqa: E402
atexit.register(_log_usage)


def claude(prompt, max_tokens=16000, model="claude-sonnet-5-5"):
    max_tokens = max(max_tokens, 32000)  # 考える分で上限に達して本文が空になるのを防ぐ（11/27 再試行が多発）
    body = {"model": model, "max_tokens": max_tokens, "messages": [{"role": "user", "content": prompt}]}
    for _ in range(3):
        r = requests.post("https://api.anthropic.com/v1/messages", timeout=300, json=body,
                          headers={"x-api-key": os.environ["ANTHROPIC_API_KEY"], "anthropic-version": "2023-06-01"})
        if r.status_code == 200:
            u, m = r.json().get("usage", {}), USAGE.setdefault(model, {"calls": 0, "in": 0, "out": 0})
            m["calls"] += 1; m["in"] += u.get("input_tokens", 0); m["out"] += u.get("output_tokens", 0)
            spend.add(model, u.get("input_tokens", 0), u.get("output_tokens", 0))
            txt = "".join(c.get("text", "") for c in r.json()["content"] if c.get("type") == "text")
            m = re.search(r"\{.*\}", txt, re.S)
            if m:
                try:
                    return json.loads(m.group(0))
                except json.JSONDecodeError:
                    pass
        try:
            j = r.json(); why = f"stop={j.get('stop_reason')} out={j.get('usage', {}).get('output_tokens')}"
        except Exception:
            why = r.text[:200]
        log("応答が不正、再試行", r.status_code, why)
        time.sleep(5)
    return None


def ok(slides):
    return 8 <= len(slides) <= 13 and all(len(x) <= 50 for x in slides)


STAGES = ["会社（上司・同僚）", "義母・義実家", "ママ友・PTA", "元夫・元妻", "ご近所・マンション", "お店（客と店員）", "親戚の集まり", "取引先・営業先"]


MIN_SCORE = 56  # 70点満点（7軸・文章の質を追加 11/29）。これ未満なら書き直す（2026-11-26 ボケ廃止で話一本に）
HIT_SAMPLE = "部長が全社員の前で読み上げたのは、私が書いた部長自身の退職願だった。"  # 実績5.3万回・フォロー3


def ask_claude(kind, stage=None, extra="", tries=3, strict=True):
    """3本書く→採点→最高点が基準未満なら1回だけ書き直し、良い方を採る。"""
    best = None
    for attempt in range(tries):  # 12/1 51点のパンの話が「話が入ってこない」と言われた → 3回まで書き直す
        r = _ask_once(kind, stage, extra)
        sc = r[3]
        log(f"試行{attempt+1}: 最高点 {sc}")
        if best is None or sc > best[3]:
            best = r
        if sc >= MIN_SCORE:
            break
    if strict and best[3] < FLOOR_SCORE:
        raise LowScore(f"{kind}: 最高 {best[3]} 点（{FLOOR_SCORE}点未満）")
    return best[0], best[1], best[2]


class LowScore(Exception):
    pass


FLOOR_SCORE = 53  # これ未満は出さない（ジャンルを変えて作り直す）


LOGLINES = """あなたはヒット連発の短編ドラマの企画担当です。日本の30〜60代がスマホで読む「1枚1文」の話の企画を出してください。
ジャンル: {kind}
条件: 一行あらすじ（60字以内）を20個。どれも「誰が・誰に・何をされて・どうやって・どうなる」が一文でわかること。
- 生活の『あるある』（家事、職場、義実家、近所、店、学校行事など）に根ざし、読者の半分以上が『いる、こういう人』と思えること
- 決め手になる具体的な『物』か『一言』を必ず入れる（領収書、回覧板、LINEの既読、ハンコ、レシート、席順表 など）
- 複雑な仕掛けや専門知識が必要なものは不可。説明なしで小学生でもわかる仕組みだけ
JSONだけを返す: {{"loglines": [20個]}}"""

PICK = """次の一行あらすじ20個から、Instagramで一番読まれ・友だちに送られそうなものを厳しく3つ選んでください。
基準: ①一読でわかる ②『いる、こういう人』と思える ③オチの仕組みがシンプルで気持ちいい ④最近の話と似ていない
最近出した話:
{recent}
【候補】
{cands}
JSONだけを返す: {{"picks": ["選んだあらすじ1", "2", "3"]}}"""

READER = """あなたは初めてこの話を読む、ふつうの50代の読者です。スマホで1枚ずつ読みました。
【話】
{body}
質問: ①3行で、何が起きたか要約して。 ②相手はなぜ負けた（または、なぜその結末になった）の？ ③わかりにくかった枚数（番号）と理由。なければ空。
③では、次も必ず「わかりにくい」に入れる（2026-12-09 ママ友と合宿費の話で「意味がわからない」とコメントが来た）：
- 辻褄が合わない所（例：記録に私の名前しかないのに、相手が「お宅だけ未入金」と言える理由が書いていない）
- 登場人物が、なぜその行動をしたのかが書いていない所
- 「親友のママ友」のように、誰のことか一度で決まらない呼び方
- 物（控え・通帳など）が話の中でどう効いたのかが書いていない所
自分で好意的に補って読まない。書いていないことは、わからないとして指摘する。
JSONだけを返す: {{"summary": "...", "why": "...", "unclear": [{{"no": 番号, "reason": "..."}}], "understood": true/false}}"""

FIX = """次の話は、読者に『わかりにくい』と言われました。指摘された所だけを直して、一度で誰でもわかる話にしてください。
話の流れ・つかみ（1枚目）・オチは変えない。1枚1文・40字以内・枚数は{n}。{style}時間は前から順に。
【読者の指摘】
{notes}
【話】
{body}
JSONだけを返す: {{"slides": [...]}}"""


def pick_loglines(kind_text, recent):
    r = claude(LOGLINES.format(kind=kind_text))
    cands = (r or {}).get("loglines") or []
    if len(cands) < 5:
        return []
    p = claude(PICK.format(recent=recent or "（なし）", cands="\n".join(f"- {c}" for c in cands)), max_tokens=16000, model=JUDGE_MODEL)
    picks = (p or {}).get("picks") or []
    log("企画:", picks)
    return picks[:3]


READER_MODEL = "claude-haiku-5-5"  # 12/4 読者役は一番軽いモデルに（ふつうの読者に近く、わからない所で止まりやすい。費用も安い）


def reader_check(slides, style="大人向けの小説の文体を崩さない。", n="9〜12枚", note=""):
    """別のAIに『初めての読者』として読ませ、わからない所があれば直す（最大2回）。"""
    for _ in range(2):
        body = "\n".join(f"{i}. {x}" for i, x in enumerate(slides, 1))
        r = claude(PART_NOTE + note + READER.format(body=body), max_tokens=8000, model=READER_MODEL)
        if not r:
            return slides
        log("読者テスト:", r.get("summary", "")[:80], "| わかりにくい:", r.get("unclear"))
        if r.get("understood") and not r.get("unclear"):
            return slides
        f = claude(FIX.format(notes=json.dumps(r, ensure_ascii=False), body=body, style=style, n=n), max_tokens=24000, model="claude-opus-5-5")
        new = [x.strip() for x in (f or {}).get("slides", []) if x.strip()]
        if not new or not (ok(new) or n != "9〜12枚" and all(len(x) <= 60 for x in new)):
            return slides
        slides = new
    return slides


LOGIC = """あなたは話の辻褄を確かめる、意地の悪い編集者です。書いていないことは補わずに読みます。
【話】
{body}
次の4つに、話に書いてあることだけで答えてください。
①主な登場人物それぞれが、何をしたか、なぜそうしたか（理由が書いていなければ「書いていない」）
②決め手になった物・証拠（通帳・控え・手帳など）は、何を証明したか。なぜそれで相手が言い逃れできなくなったか
③話の中で矛盾している所（例：記録には私の名前しかないのに、私が未入金と言われる理由が書いていない）
④誰のことか一度で決まらない呼び方
③④が1つもなく、①②に「書いていない」がなければ ok=true。
JSONだけを返す: {{"answers": "...", "problems": [{{"no": 枚の番号, "reason": "..."}}], "ok": true/false}}"""


def logic_check(slides, style="大人向けの小説の文体を崩さない。", n="9〜12枚"):
    """2026-12-09 「意味がわからない」が2回目。読者テストは好意的に補ってしまう → Opusに辻褄だけを問い詰めさせ、穴があれば直す（最大2回）"""
    for _ in range(2):
        body = "\n".join(f"{i}. {x}" for i, x in enumerate(slides, 1))
        r = claude(LOGIC.format(body=body), max_tokens=12000, model=JUDGE_MODEL)
        if not r:
            return slides
        log("辻褄チェック:", r.get("ok"), r.get("problems"))
        if r.get("ok") and not r.get("problems"):
            return slides
        notes = {"unclear": r.get("problems", []), "answers": r.get("answers", "")}
        f = claude(FIX.format(notes=json.dumps(notes, ensure_ascii=False), body=body, style=style, n=n) +
                   "\n矛盾は、理由や事実を1枚足すか書き換えて、話の中で説明がつくようにする。", max_tokens=24000, model="claude-opus-5-5")
        new = [x.strip() for x in (f or {}).get("slides", []) if x.strip()]
        if not new or not (ok(new) or n != "9〜12枚" and all(len(x) <= 60 for x in new)):
            return slides
        slides = new
    return slides


TEXTLINT_DIR = Path(__file__).parent / "textlint"

LINTFIX = """次の話（1枚1文のカルーセル）を日本語チェックにかけたら、下の指摘が出ました。指摘された枚だけを、意味と話の流れを変えずに読みやすく直してください。
- 長い漢数字（例: 一万四千二百二十九円）は算用数字（14,229円）にする。漢字が5字以上続く所は、ひらがなや言い換えでほどく
- 同じ助詞の重なり、二重否定、ら抜き、重複した言い回しを直す
- 1枚に文が2つある枚は、1文にまとめる（セリフの前の地の文はそのままでよい）。煽り言葉は消して出来事で見せる
- 「登場人物が4人目」の指摘は、その人物を消すか、すでに出ている人物に役を移す。その人物が出てくる枚はすべて直してよい
- 「1枚目に数字かセリフがない」の指摘は、1枚目の意味と驚きを変えずに、具体的な数字かセリフを1つ入れる
- 「2回目の回想」の指摘は、回想をやめて今の出来事として書く
- 1枚40字以内。大人向けの小説の文体は崩さない。指摘に関係ない枚は出さない
【指摘】
{notes}
【話】
{body}
JSONだけを返す: {{"fixes": [{{"no": 枚の番号, "text": "直した1文"}}]}}"""


def textlint_issues(slides):
    """無料の日本語チェック（textlint）。指摘を [(枚番号, 内容)] で返す。使えないときは空。"""
    import subprocess, tempfile
    bin_ = TEXTLINT_DIR / "node_modules" / ".bin" / "textlint"
    if not bin_.exists():
        return []
    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as f:
        f.write("\n\n".join(x.replace("\n", " ") for x in slides) + "\n")
        path = f.name
    try:
        r = subprocess.run([str(bin_), "--rulesdir", "rules", "--format", "json", path], cwd=TEXTLINT_DIR, capture_output=True, text=True, timeout=120)
        msgs = json.loads(r.stdout or "[]")[0]["messages"] if r.stdout.strip() else []
    except Exception as e:
        log("textlintに失敗:", e)
        return []
    finally:
        os.unlink(path)
    return [((m["line"] + 1) // 2, m["message"].split("\n")[0]) for m in msgs]


def lint_fix(slides):
    """textlintの指摘があれば、その枚だけ直す。指摘が減ったときだけ採用。"""
    iss = textlint_issues(slides)
    if not iss:
        log("日本語チェック: 指摘なし")
        return slides
    log("日本語チェック:", iss)
    body = "\n".join(f"{i}. {x}" for i, x in enumerate(slides, 1))
    notes = "\n".join(f"{n}枚目: {m}" for n, m in iss)
    r = claude(LINTFIX.format(notes=notes, body=body), max_tokens=16000)
    new = list(slides)
    for fx in (r or {}).get("fixes", []):
        try:
            i = int(fx["no"]) - 1
            t = fx["text"].strip()
            if 0 <= i < len(new) and t and len(t) <= 50:
                new[i] = t
        except Exception:
            pass
    after = textlint_issues(new)
    if len(after) < len(iss):
        log(f"日本語チェック: 指摘 {len(iss)}→{len(after)} 件")
        return new
    return slides


INSIGHTS = Path(__file__).parent / "insights.md"


def insights_text():
    return ("\n\n【このアカウントの数字から分かったこと（参考にする）】\n" + INSIGHTS.read_text(encoding="utf-8")) if INSIGHTS.exists() else ""


def lessons():
    """作り方の手引き＋実際の数字から学ぶ（伸びた話と伸びなかった話の1枚目と全文の一部）。"""
    out = []
    craft = Path(__file__).parent / "story_craft.md"
    if craft.exists():
        out.append("【短編の書き方の手引き】\n" + craft.read_text(encoding="utf-8"))
    if INSIGHTS.exists():
        out.append("【このアカウントの数字から分かったこと（毎週更新）】\n" + INSIGHTS.read_text(encoding="utf-8"))
    try:
        rep = json.loads((Path(__file__).parent / "reports" / "ig_latest.json").read_text(encoding="utf-8"))
        rows = [r for r in rep["rows"] if r.get("story_kind") and r.get("story_kind") not in ("top5", "iyada", "meisaku") and r.get("views")]
        rows.sort(key=lambda r: -r["views"])
        def first(r):
            return re.sub(r"^【[^】]*】", "", r.get("first_line", ""))[:60]
        if len(rows) >= 4:
            out.append("【実際の数字：よく読まれた1枚目】\n" + "\n".join(f"・{first(r)}（{r['views']:,}回）" for r in rows[:3]))
            out.append("【実際の数字：読まれなかった1枚目（こうしない）】\n" + "\n".join(f"・{first(r)}（{r['views']:,}回）" for r in rows[-3:]))
        # 一番伸びた話の全文を、質の手本として渡す（中身はまねしない）
        st = load_state()
        top = rows[0]["first_line"] if rows else ""
        for k in st["posted"]:
            try:
                sl = json.loads((OUT / k / "story.json").read_text(encoding="utf-8"))["slides"]
            except Exception:
                continue
            if sl and sl[0][:15] in top:
                out.append("【いちばん読まれた話の全文（構成と伏線の手本。題材・人物・仕掛けはまねしない）】\n" + "\n".join(sl))
                break
    except Exception as e:
        log("学習データなし:", e)
    return "\n\n".join(out)


def _ask_once(kind, stage=None, extra=""):
    global LESSONS
    LESSONS = lessons()
    drafts = []
    base = KINDS[kind] + (f"。今回の舞台は「{stage}」" if stage else "") + STAKES
    picks = [] if ("続編" in extra or "後編" in extra) else pick_loglines(base, extra)
    for i in range(3):
        idea = f"。\nこの企画で書く：「{picks[i]}」" if i < len(picks) else ""
        d = claude(LESSONS + "\n\n" + PROMPT.format(kind=base + extra + idea), max_tokens=24000, model="claude-opus-5-5")  # 12/11 本文もOpusに
        if d and ok([x.strip() for x in d.get("slides", []) if x.strip()]):
            drafts.append(d)
    if not drafts:
        raise RuntimeError("話を作れませんでした")
    text = "\n\n".join(f"【下書き{i+1}】\n" + "\n".join(d["slides"]) for i, d in enumerate(drafts))
    # 仕上げ（選定・推敲・校正）は一番賢いOpusで行う
    final = claude(f"基準：これまでで一番伸びた話の1枚目は「{HIT_SAMPLE}」（5.3万回・フォロー獲得）。これより弱い1枚目には厳しく点をつけること（ただし内容や構成をまねた話は減点。似た話が続くと読者は飽きる）。\n\n" + CRITIC.format(n=len(drafts), drafts=text), max_tokens=24000, model="claude-opus-5-5")
    if final and ok([x.strip() for x in final.get("slides", []) if x.strip()]):
        log("採点:", final.get("scores"))
        src = final
    else:
        log("編集が失敗したので下書き1を使う")
        src = drafts[0]
    slides = [x.strip() for x in src["slides"] if x.strip()]
    slides[0] = sharpen_hook(slides)
    slides = logic_check(slides)  # 12/9 辻褄を先に固める
    slides = reader_check(slides)
    slides = lint_fix(slides)  # 12/4 無料の日本語チェック（textlint）
    try:
        score = max(int(x) for x in (final or {}).get("scores") or [0])
    except Exception:
        score = 0
    return slides, src.get("question") or drafts[0].get("question", "あなたならどうする？"), (src.get("tags") or drafts[0].get("tags", []))[:6], score


HOOK = """あなたはInstagramの見出し職人です。次の話（1枚1文のカルーセル）の1枚目だけを、もっと指が止まる1文にしたい。
基準：これまでで一番伸びた1枚目は「{hit}」（5.3万回）。この強さ以上を目指す。
条件：
- 話の中身と矛盾しない（ネタばらしはしない。結末は書かない）
- 「ありえない瞬間」「え、なんで？」と思わせる場面を、具体的な人と物で見せる
- 30字以内、1文。1秒で意味がわかること（カギカッコの入れ子、名詞の詰め込み、場所の説明は禁止）。ひとつの衝撃的な場面だけを見せる
- 例（伸びた1枚目）：「留学を「金はない」と断った母の手帳に「渡航費あと8万」。」（2026-12-06、3.5時間で2.2万回。言ったことと書いてあったことの食い違いを1行で見せる形）、「眠る夫の指でスマホを開けたら、私の二十年前の嘘が出てきた。」「部長が全社員の前で読み上げたのは、私が書いた部長自身の退職願だった。」
- 一番強い形：文の前半で読者が「よくある展開」（浮気、借金、隠しごと、いじわる等）を一瞬で想像し、後半でそれを裏切る。例の「夫のスマホ→（浮気？）→出てきたのは私の嘘」がこの形（15.9万回）。ただし同じ題材（スマホ・浮気）の使い回しは禁止
- 1枚目には「失うものの大きさ」（金額、夫・妻・親・上司、秘密、クビ・離婚など）が見えること。食べ物や日用品の好き嫌いのような小さい話は弱い
- 本文の文体は大人向けでよいが、1枚目だけは平易で強く。絵文字なし
- 12/28〜 必ず次の5つの型のどれかにする（実際に伸びた型）：
  ①やましい行動＋予想の逆（夫のスマホを開けたら、出てきたのは私の秘密）
  ②お金の具体的な数字＋立場逆転（三万円払った息子の名前を、ママ友が名簿から消した 4.7万）
  ③疑った相手の正体が身内（夫の浮気相手だと疑った先にいたのは、十年無視してきた父 3.0万）
  ④言いふらした人が言いふらされる・やった人に返る（回覧板に「毎晩男を連れ込む」と書いたが、その男は… 3.1万）
  ⑤家族の別れの直後の不思議（祖父の携帯を解約した翌晩、遠くの母が玄関に立っていた 2.4万）
- 12/28 本人と決めた鉄則：中身の正体は隠す。でも「誰の・何が」は具体的に書く（「私の二十年前の嘘」「部長自身の退職願」「十年無視してきた父」のように、意外な当事者・物を名指しする）。
  「言えなかったこと」「捨てられなかったもの」「聞いてはいけない名前」「ある写真」のようにぼかすと、場面が浮かばず流される。
  良い例：「夫の財布から抜いたレシートに、十五年前の私の名前があった。」「捨てようとした義母の箱に、十年分の私宛ての手紙があった。」「父の遺品の金庫をこじ開けたら、四十年前の母への謝罪文が入っていた。」「夫のドラレコに映っていたのは、毎週金曜の嘘だった。」
  「勝手に」は書かない（やましさは行動で伝わる）。年数は話の中で辻褄が合うものだけ（三十年前の携帯メールのような無理はだめ）。
- 「〜を開けたら／見たら／調べたら」の形は、直近の1枚目に同じ形があれば使わない（一覧で同じ投稿に見えて飛ばされる）。直近の1枚目：{recent}
- 禁止：不思議なだけで、何が懸かっているか（お金・浮気・家族・職場の立場）がわからない1枚目。例「財布が冷凍庫から出た朝、夫は『よく冷えてるな』と笑った。」→0.5万
- 今の1枚目より弱いなら、今の1枚目をそのまま選ぶ
- 基準の文の言い回しや形（「〜が読み上げたのは、〜だった」）はまねしない
候補を12個書く。形を散らす（食い違い型、数字型、セリフ型、立場逆転型など）。
【今の1枚目】{cur}
【話の全体】
{body}
JSONだけを返す: {{"candidates": [12個]}}"""


HOOK_JUDGE = """あなたはInstagramの一覧を親指で流している50代です。1枚目の文だけを見て、指が止まるかを判断します。
このアカウントの実際の数字（1枚目→閲覧数）：
- 眠る夫の指でスマホを開けたら、私の二十年前の嘘が出てきた。→ 18.6万
- 部長が全社員の前で読み上げたのは、私が書いた部長自身の退職願だった。→ 7.2万
- 留学を「金はない」と断った母の手帳に「渡航費あと8万」。→ 4.2万
- 三万円払った息子の名前を、親友のママ友が名簿から消した。→ 4.7万
- 回覧板に「403は毎晩男を連れ込む」と書いたが、その男は私の…→ 3.1万
- 夫の浮気相手だと疑った先にいたのは、私が十年無視してきた父だった。→ 3.0万
- 祖父の携帯を解約した翌晩、六百キロ離れて暮らす母が突然玄関に立っていた。→ 2.4万
- 財布が冷凍庫から出た朝、夫は「よく冷えてるな」と笑った。→ 0.5万（不思議なだけで何が懸かっているかわからない）
- 娘のお年玉十万円を使い込んだと私が責めた義母を、かばったのは娘だった。→ 0.5万
- 兄嫁が出した百万円の借用書は、父が死んだ翌日の日付だった。→ 0.4万
- 三年間ついた嘘は、毎朝頼む大嫌いなカレーパンだった。→ 0.4万
伸びた1枚目は、読んだ瞬間に「え、なんで？」と頭の中に1つの場面が浮かぶ。伸びなかった1枚目は、人と物が多くて場面が浮かぶ前に流れる。
次の候補を、指が止まる順に並べ、上位1つの閲覧数を予想して。今の1枚目より弱ければ今の1枚目を選ぶ。
【今の1枚目】{cur}
【候補】
{cands}
JSONだけを返す: {{"ranking": ["..."], "best": "選んだ1文", "why": "..."}}"""


def recent_hooks(n=7):
    """直近の話の1枚目（stories/*/story.json の1枚目）。同じ形の連続を避けるため（12/28）"""
    out = []
    for f in sorted(OUT.glob("*/story.json"))[-n:]:
        try:
            out.append(json.loads(f.read_text(encoding="utf-8"))["slides"][0])
        except Exception:
            pass
    return "／".join(out) or "（なし）"


def sharpen_hook(slides):
    """1枚目（つかみ）だけ専用に5案出して一番強いものに差し替える。失敗したら元のまま。"""
    try:
        r = claude(HOOK.format(hit=HIT_SAMPLE, cur=slides[0], body="\n".join(slides), recent=recent_hooks()), max_tokens=16000, model="claude-opus-5-5")
        cands = [c.strip() for c in (r or {}).get("candidates", []) if c and len(c.strip()) <= 40]
        if not cands:
            return slides[0]
        j = claude(HOOK_JUDGE.format(cur=slides[0], cands="\n".join(f"- {c}" for c in cands)), max_tokens=12000, model=JUDGE_MODEL)
        log("1枚目の審査:", (j or {}).get("why", "")[:120])
        b = (j or {}).get("best", "").strip()
        if b and len(b) <= 50:
            log("つかみ:", slides[0], "→", b)
            return b
    except Exception as e:
        log("つかみ調整に失敗:", e)
    return slides[0]


# ---- 伸び始めた話を早めに見つけて、次の枠で続編を出す（10万回を待たない） ----
HOT_MIN_VIEWS = 10000      # 最低これだけ見られている
HOT_PER_HOUR = 1500        # 1時間あたりの伸び（部長の話は約2,700回/時、ふつうの話は500〜600回/時）
HOT_WINDOW_H = (4, 36)     # 投稿から4〜36時間の話だけを見る


def find_hot(st):
    tok, uid = os.environ.get("IG_ACCESS_TOKEN"), os.environ.get("IG_USER_ID")
    if not tok:
        return None
    best = None
    for i, (k, v) in enumerate(st["posted"].items(), 1):
        if v.get("sequel_done") or not v.get("media_id"):
            continue
        try:
            age = (now() - datetime.datetime.fromisoformat(v["time"])).total_seconds() / 3600
        except Exception:
            continue
        if not (HOT_WINDOW_H[0] <= age <= HOT_WINDOW_H[1]):
            continue
        try:
            d = api("GET", f"{v['media_id']}/insights", tok, metric="views")
            views = int(d["data"][0]["values"][0]["value"])
        except Exception as e:
            log("閲覧数を取れず:", k, e); continue
        pace = views / max(age, 1)
        log(f"伸び確認: {k} {views}回 / {age:.1f}時間 = {pace:.0f}回/時")
        if views >= HOT_MIN_VIEWS and pace >= HOT_PER_HOUR and (best is None or pace > best[3]):
            best = (k, v, i, pace)
    return best


def sequel_extra(k, no):
    try:
        orig = json.loads((OUT / k / "story.json").read_text(encoding="utf-8"))["slides"]
    except Exception:
        return None
    return ("。\n今回は大好評だった前作（No." + str(no) + "）の続編。同じ登場人物（役割の呼び名も同じ）の『その後』を書く。\n"
            "前作を読んでいない人にも分かるように、2〜3枚目で前作のあらすじを1〜2文だけ入れる。\n"
            "1枚目は前作を知らなくても指が止まる『ありえない瞬間』にする（『続編です』とは書かない）。\n"
            "前作よりさらに大きな意外とスカッとを用意する。前作の決めゼリフを最後に1回だけ効かせてよい。\n"
            "【前作】\n" + "\n".join(orig))


def recent_summary(st, n=12):
    lines = []
    for k in list(st["posted"])[-n:]:
        try:
            sl = json.loads((OUT / k / "story.json").read_text(encoding="utf-8"))["slides"]
            lines.append("・" + sl[0] + " … " + sl[-1])
        except Exception:
            pass
    return "\n".join(lines)


# ---- 「TOP5」投稿（2026-11-30 本人OK）：火曜のお昼＝A、金曜のお昼＝B。顔写真は使わず、行動・口ぐせを文字で ----
TOP5_FROM = "2026-12-01"
TOP5_DAYS = {1: "A", 4: "B"}  # 月=0 … 火=1, 金=4
TOP5_THEME = {
    "A": "異性が一瞬で冷める『行動』TOP5（例：店員への態度、割り勘のしかた、スマホの扱い）。今回は男性の行動か女性の行動のどちらか一方に絞る",
    "B": "性格が悪い人がよく言う『口ぐせ』TOP5（例：職場・ママ友・親戚の集まりなどで聞くセリフ）",
}
# 2026-12-08 TOP5のテーマを順番に回す（毎日18時のTOP5で、同じテーマは10日に1回まで）
TOP5_ROTATION = [
    "異性が一瞬で冷める『行動』TOP5（男性の行動に絞る）",
    "性格が悪い人がよく言う『口ぐせ』TOP5（例：職場・ママ友・親戚の集まりなどで聞くセリフ）",
    "『仕事ができない人』が会議や職場でやりがちな行動TOP5",
    "お金が貯まらない人に共通する、毎日の小さな習慣TOP5",
    "店員さんが内心うんざりしている客の行動TOP5",
    "『感じのいい人』が無意識にやっていることTOP5",
    "義実家で言われて、笑顔の裏でイラッとする一言TOP5",
    "異性が一瞬で冷める『行動』TOP5（女性の行動に絞る）",
    "LINEで『この人とは合わない』と思われる送り方TOP5",
    "50代になって『もっと早くやめればよかった』と思うことTOP5",
]


def top5_theme(typ):
    if typ == "R":
        return TOP5_ROTATION[now().toordinal() % len(TOP5_ROTATION)]
    return TOP5_THEME[typ]


TOP5 = """Instagramで保存・シェアされる「あるあるTOP5」のカルーセルを作ってください。読者は日本の30〜60代。
テーマ: {theme}
条件:
- 見た目や体型・顔・年齢・性別そのものをけなさない。けなすのは「行動」や「言葉」だけ。特定の職業・地域・国籍・病気をからかわない。
- 「いる、こういう人」と誰かの顔が浮かび、友だちに送りたくなる具体的な場面にする。
- 題名（1枚目）は25字以内で、思わず続きを見たくなる一文。
- 第5位→第1位の順。各位は「見出し（15字以内）」と「ひと言の説明（40字以内・なぜ冷めるのか／なぜ性格が悪く聞こえるのか）」。第1位が一番納得できるものに。
- 文体は大人向け。煽り言葉（まさかの、ヤバすぎ等）や絵文字は使わない。
- 最近出したTOP5と同じ項目は使わない：
{recent}
JSONだけを返す: {{"title": "...", "items": [{{"rank": 5, "head": "...", "body": "..."}}, ... 5個], "question": "コメントを促す問いかけ（30字以内）", "tags": ["#..."]}}"""


def top5_type(nxt_slot):
    if now().date().isoformat() < TOP5_FROM or nxt_slot is None:
        return None
    if now().date().isoformat() >= STORY3_FROM:
        # 12/4から朝7:30は話にする（12/3 分析：話の中央値2.3万回、TOP5は1.5万回）。TOP5は18:00だけ、AとBを1日おき
        if (nxt_slot.hour, nxt_slot.minute) == (18, 0):
            # 2026-12-08 修正：A/Bの2テーマ交互だと同じ題（性格が悪い人の口ぐせ）が2日おきに出て、No.44は閲覧が激減した。テーマを順番に回す
            return "R"
        return None
    if now().date().isoformat() >= FOUR_FROM:
        return {(7, 30): "A", (18, 0): "B"}.get((nxt_slot.hour, nxt_slot.minute))
    if (nxt_slot.hour, nxt_slot.minute) != (11, 30):
        return None
    return TOP5_DAYS.get(now().weekday())


def rank_slide(rank, head, body):
    """TOP5の1位ずつ：順位（小・金）、見出し（大）、説明（小・灰）。"""
    im = Image.new("RGB", (W, H), BLK)  # 2026-12-06 表紙と同じ黒地に
    d = ImageDraw.Draw(im)
    f1, f2, f3 = font(56), font(76), font(46)
    head_l = wrap_ja(d, head, f2, W - 220)
    body_l = sum((wrap_ja(d, t, f3, W - 260) for t in body.split("\n") if t), [])
    total = 90 + 40 + len(head_l) * 110 + 60 + len(body_l) * 72
    y = (H - total) // 2 - 40
    t = f"第{rank}位"
    d.text(((W - d.textlength(t, font=f1)) / 2, y), t, font=f1, fill=YEL); y += 90 + 40
    for ln in head_l:
        d.text(((W - d.textlength(ln, font=f2)) / 2, y), ln, font=f2, fill=(240, 236, 226)); y += 110
    y += 60
    for ln in body_l:
        d.text(((W - d.textlength(ln, font=f3)) / 2, y), ln, font=f3, fill=(170, 170, 175)); y += 72
    m = "1分で読める話｜毎日更新"
    fs = font(26)
    d.text(((W - d.textlength(m, font=fs)) / 2, H - 110), m, font=fs, fill=(120, 120, 125))
    return im


def build_top5(st, typ, key, today):
    recent = []
    for k, v in st["posted"].items():
        if v.get("kind") == "top5":
            try:
                recent.append(" / ".join(json.loads((OUT / k / "story.json").read_text(encoding="utf-8"))["slides"][:6]))  # 題名と各位（1日2本になったので中身まで見せて重複を防ぐ）
            except Exception:
                pass
    d = claude(TOP5.format(theme=top5_theme(typ), recent="\n".join(recent[-14:]) or "（なし）") + insights_text(), max_tokens=32000, model="claude-opus-5-5")
    items = sorted(d["items"], key=lambda x: -int(x["rank"]))[:5]
    out = OUT / key
    out.mkdir(parents=True, exist_ok=True)
    no = len(st["posted"]) + 1
    series = f"あるあるTOP5 No.{no}"
    slides = [d["title"]] + [f"第{it['rank']}位\n{it['head']}\n\n{it['body']}" for it in items]
    cover(slides[0], series, "top5").save(out / "1.jpg", quality=90)
    for i, it in enumerate(items, 2):
        rank_slide(it["rank"], it["head"], it["body"]).save(out / f"{i}.jpg", quality=90)
    slide(d["question"] + "\nコメントで教えてください。\n\n思い当たる人がいたら、\nそっと送ってあげてください。", None, "donden").save(out / f"{len(slides)+1}.jpg", quality=90)
    three = 7 in slot_hours()
    when = ("毎日7時半・11時半・18時・22時半に更新" if 18 in slot_hours() or now().date().isoformat() >= FOUR_FROM
            else "毎日7時半・11時半・22時半に更新" if three else "毎日11時半と22時半に更新")
    nxt_t5 = "今日のお昼11時半" if now().hour < 10 else "今夜22時半"
    slide(f"次の話は、\n{nxt_t5}に更新します。\nフォローしておくと、\n見逃しません。", when, "donden").save(out / f"{len(slides)+2}.jpg", quality=90)
    caption = (f"【{series}】{d['title']}\n\n" + "\n".join(f"第{it['rank']}位 {it['head']}" for it in items)
               + f"\n\n{d['question']} コメントで教えてね👇\n\n思い当たる人がいたら、紙ひこうきのマークで送ってみてください✈️\n\n"
               + f"{when}。フォローしておくと見逃しません📖\n\n※AIで作成しています。特定の人物を指すものではありません。\n\n"
               + " ".join(dict.fromkeys((d.get("tags") or [])[:5] + ["#あるある", "#ランキング"])))
    (out / "caption.txt").write_text(caption, encoding="utf-8")
    (out / "story.json").write_text(json.dumps({"kind": "top5", "slides": slides}, ensure_ascii=False, indent=1), encoding="utf-8")
    st["pending"] = {"dir": key, "kind": "top5", "part": None, "no": no}
    save_state(st)
    log("作成(TOP5):", key, typ, d["title"])
    return 0


# ===== 名作を〇〇語で（12/3 本人の依頼）=====
# AIに筋を作らせると辻褄が合わないと言われたため、著作権の切れた名作の筋を借り、話し方で笑わせる
MEISAKU_FROM = "2026-12-04"
MEISAKU_STYLES = [
    ("ギャルが書いてみた", "ギャル語。「エモすぎん？」「ガチ」「塩すぎ」「〜なんだが？」などを使い、登場人物に軽くツッコむ。年齢や学生だとは書かない"),
    ("関西のおかんが話してみた", "関西のおかんの話し言葉。「あんた聞いて」「ほんでな」「知らんけど」。途中でアメちゃんや値段の話に脱線しかける"),
    ("体育会系の上司が語ってみた", "体育会系の上司。「いいか、よく聞け」「根性だ」「押忍」。なんでも根性論と飲み会の話にしたがる"),
    ("武士が語ってみた", "時代劇の武士の言葉。「〜でござる」「かたじけない」「なんと！」。現代の物（スマホ、コンビニ）に毎回とまどう"),
    ("ビジネスメール風に書いてみた", "ていねいすぎるビジネスメール。「お世話になっております」「念のため確認ですが」「取り急ぎご報告まで」。悲劇もすべて事務連絡にする"),
    ("酔っ払いのおじさんが語ってみた", "居酒屋で酔ったおじさん。「いい話なんだよ、これが」「……で、どこまで話したっけ」。ときどき自分の昔話がまざる"),
]
MEISAKU = """著作権の切れた名作の筋を使って、Instagramの1枚1文カルーセルを作ってください。読者は日本の30〜60代。スマホで流し読みします。

原作：{author}『{title}』
原作の筋：{plot}

書き方：この名作を「{style_name}」という形で書きます。話し方は {style}。

ルール：
- 原作の筋（出来事の順番と結末）は変えない。勝手に新しい仕掛けや人物を足さない。舞台を今の日本に置きかえるのはよい。
- 笑いは「名作がこの話し方で語られるギャップ」と、話し手の短いツッコミで出す。登場人物や読者をばかにしない。
- 1枚目（slides[0]）は2行。1行目は結末をにおわせて続きが気になる一言（例「10年かけて返した借金。原因は、まさかの――」。結末そのものは書かない）。改行して2行目に「{author}『{title}』を、{style_name}」。合わせて45字以内。
- 2枚目から最後の前まで：10〜12枚。1枚40字以内。短く、テンポよく。説明しすぎない。
- 一番の山場（結末）は、最後から2〜3枚目に置く。読者が「えっ」となる1文を、それだけで1枚にする。
- 原作を知らない人にも、筋が一回で分かること。
- どの1枚も、話を1歩前に進める出来事を必ず書く。ツッコミは出来事の文のあとに短く添えるだけ。ツッコミだけの1枚は、全体で2枚まで（結末のあとの「オチのひと言」は除く）。
- 結末の種明かしは1つだけ。読者が覚えておくべき事実（伏線）は2つまで。
- 最後に、読者が答えやすい2択の問いを1つ（questionに入れる。例「あなたなら〜する？しない？」）。
- 差別、下品な言葉、実在の人や会社の名前は使わない。

JSONだけを返してください：{{"slides":["1枚目", "..."], "question":"問い", "tags":["#タグ", "..."]}}
"""


def meisaku_day(nxt_slot):
    if nxt_slot is None or now().date().isoformat() < MEISAKU_FROM:
        return False
    return (nxt_slot.hour, nxt_slot.minute) == (11, 30) and now().weekday() not in PART_WEEKDAYS


def build_meisaku(st, key, today):
    src = json.loads((Path(__file__).parent / "meisaku_sources.json").read_text(encoding="utf-8"))
    used = [v.get("src") for v in st["posted"].values() if v.get("kind") == "meisaku"]
    n = len(used)
    cand = [x for x in src if x["title"] not in used] or src
    s0 = cand[0]
    style_name, style = MEISAKU_STYLES[n % len(MEISAKU_STYLES)]
    d = claude(MEISAKU.format(author=s0["author"], title=s0["title"], plot=s0["plot"], style_name=style_name, style=style) + insights_text(),
               max_tokens=32000, model="claude-opus-5-5")
    slides = [x.strip() for x in d["slides"] if x.strip()]
    # 12/4 名作にも読者テスト（ギャル語などの口調はわざと。筋がわかるかだけを見る）
    slides = reader_check(slides, style=f"口調（{style_name}）はわざとなので崩さない。", n=f"{len(slides)}枚前後",
                          note=f"【注意】この話は名作『{s0['title']}』を「{style_name}」口調でわざとふざけて書き直したもの。口調や言葉づかいは指摘しない。筋がわかるかだけを見る。\n\n")
    out = OUT / key
    out.mkdir(parents=True, exist_ok=True)
    no = n + 1
    series = f"名作を、1分で。No.{no}"
    cover(slides[0], series, "meisaku").save(out / "1.jpg", quality=90)
    for i, t in enumerate(slides[1:], 2):
        slide(t, None, "sukatto").save(out / f"{i}.jpg", quality=90)
    k = len(slides)
    slide(d["question"] + "\nコメントで教えてください。", None, "sukatto").save(out / f"{k+1}.jpg", quality=90)
    yr = "古典落語" if s0["author"] == "落語" else f"{s0['author']}『{s0['title']}』（{s0['year']}年）"
    gen = "昔から語りつがれてきた落語" if s0["author"] == "落語" else "この名作"
    slide(f"原案\n{yr if s0['author'] != '落語' else '古典落語『' + s0['title'] + '』'}\n\n{gen}を、\n{style_name}。", "名作を、1分で。", "sukatto").save(out / f"{k+2}.jpg", quality=90)
    credit = f"古典落語『{s0['title']}』" if s0["author"] == "落語" else yr
    caption = (f"【{series}】{slides[0]}\n\n{d['question']} コメントで教えてね👇\n\n"
               + f"原案：{credit}。著作権の切れた名作の筋を、今の言葉で書き直しています。\n\n"
               + "毎日11時半と22時半に1話ずつ更新しています。フォローしておくと見逃しません📖\n\n※AIで作成しています。\n\n"
               + " ".join(dict.fromkeys((d.get("tags") or [])[:5] + ["#名作", "#1分で読める話"])))
    (out / "caption.txt").write_text(caption, encoding="utf-8")
    (out / "story.json").write_text(json.dumps({"kind": "meisaku", "src": s0["title"], "style": style_name, "slides": slides}, ensure_ascii=False, indent=1), encoding="utf-8")
    st["pending"] = {"dir": key, "kind": "meisaku", "part": None, "no": no, "src": s0["title"]}
    save_state(st)
    log("作成(名作):", key, s0["title"], style_name)
    return 0


def build(force=False):
    st = load_state()
    if st.get("pending"):
        log("未投稿の pending あり"); return 0
    today = now().date().isoformat()
    # 投稿予定の100分前〜60分後のあいだに作る（作成に10〜15分かかるため、前の回で作っておく）
    # 投稿予定の100分前〜15分後だけ作る（11/29 投稿後の遅い回で次の日の分まで古い設定で作ってしまったため）
    nxt_slot = next((t for t in slots() if t - datetime.timedelta(minutes=100) <= now() < t + datetime.timedelta(minutes=15)), None)
    slot = f"{today}_{nxt_slot.strftime('%H%M')}" if nxt_slot else f"{today}_{now().hour:02d}"
    if not force and (nxt_slot is None or slot in st["posted"]):
        log("投稿枠ではないので作りません"); return 0
    if not force and spend.over():  # 12/31 月の上限に当たって何日も止まらないよう、話はここで止めて写真投稿だけ続ける
        log(f"今月の使用額が約{spend.month_total():.1f}ドルで{spend.GUARD_USD:.0f}ドルを超えたので、月末まで話は作りません"); return 0
    if not force and slot in st.get("skip_slots", []):  # 2026-12-11 実話の手作り投稿（extra）に枠を譲る
        log("この枠は手作り投稿に譲るので作りません:", slot); return 0
    # 作ると決まったときだけ、最新の数字を取り直す（学習用。読むだけ）
    if os.environ.get("IG_ACCESS_TOKEN"):
        import subprocess
        subprocess.run([sys.executable, str(Path(__file__).parent / "ig_report.py")], check=False, env={**os.environ, "REPORT_PAGES": "1"})  # 最新50件だけ（APIを使いすぎない）
    kind = ROTATION[len(st["posted"]) % len(ROTATION)]
    stage = STAGES[len(st["posted"]) % len(STAGES)] if kind == "sukatto" else None
    t5 = None if force else top5_type(nxt_slot)
    if t5:
        return build_top5(st, t5, slot, today)
    if not force and meisaku_day(nxt_slot):
        return build_meisaku(st, slot, today)
    global PART_NOTE
    PART_NOTE = ""
    part, zen_key = None, None
    if not force and today >= PART_FROM and now().weekday() in PART_WEEKDAYS and nxt_slot is not None:
        if (nxt_slot.hour, nxt_slot.minute) == (11, 30):
            part = "前編"
        elif nxt_slot.hour == 22:
            zen_key = next((k for k, v in st["posted"].items() if k.startswith(today) and v.get("part") == "前編"), None)
            part = "後編" if zen_key else None
    sequel_of = None
    # 自動の続編は停止（2026-11-28 データ：続編1本目は元の話の約半分、続編の続編は9時間で2,767回。同じ人物の使い回しで飽きられた）
    hot = None
    extra = sequel_extra(hot[0], hot[2]) if hot else None
    if hot and extra:
        sequel_of = hot[2]
        kind, stage = hot[1]["kind"], None
        st["posted"][hot[0]]["sequel_done"] = True
        log(f"伸びている話 No.{sequel_of} の続編を作ります（{hot[3]:.0f}回/時）")
    if part == "後編":
        zen = json.loads((OUT / zen_key / "story.json").read_text(encoding="utf-8"))
        kind, stage = zen["kind"], None
        extra = ("。\nこれは今日のお昼に出した『前編』の続き（後編）。前編は一番気になるところで終わっている。"
                 "後編の1枚目は前編を読んでいない人も止まる『ありえない瞬間』にし、2枚目で前編のあらすじを1〜2文で入れる。"
                 "登場人物と呼び名は前編と同じ。前編の謎や伏線をすべて回収し、最後に大きな意外とスカッと（または感動）を必ず入れる。\n【前編】\n"
                 + "\n".join(zen["slides"]))
    elif part == "前編":
        PART_NOTE = "【注意】これは2回に分けた話の前編です。結末は今夜の後編で明かすので、最後が気になるところで終わっているのは正しい。結末がないことは指摘しないでください。\n\n"
    if not extra or part == "前編":
        extra = extra or ""
        if part == "前編":
            extra += ("。\nこれは2回に分ける話の『前編』。いつもより大きな話にし、前編は13〜16枚で、"
                      "一番気になるところ（相手の正体や決め手が明かされる直前）で止める。結末やオチは書かない。"
                      "最後の1枚は『この続きは今夜。』と読者が思わずにいられない一文にする。")
        if kind == "sukatto":
            extra += "。返し方の型は「" + TWISTS[len(st["posted"]) % len(TWISTS)] + "」。相手役は舞台に合った人物にする（会社以外の舞台で上司や部長を出さない）"
        rec = recent_summary(st)
        if rec:
            extra += ("。\n最近出した話（1枚目…最後の1枚）は次のとおり。これらと舞台・相手役・仕返しの手口・決めゼリフの形・1枚目の仕掛け（スマホを見たら〜、請求書が〜など）が似た話は書かない。伸びた話のまねもしない。"
                      "ただし『職場で手柄を取られた主人公が最後に見返す』型は一番読まれているので、舞台・決め手・セリフを変えれば使ってよい。ただし相手役の肩書き（部長・理事長・義母など）は、最近の話で使ったものと同じにしない：\n" + rec)
    try:
        slides, question, tags = ask_claude(kind, stage, extra, strict=(part is None))
    except LowScore as e:
        log("点が低いのでジャンルを変えて作り直し:", e)
        extra = re.sub(r"。返し方の型は「.*?（会社以外の舞台で上司や部長を出さない）", "", extra, flags=re.S)
        kind = "donden" if kind != "donden" else "naki"
        slides, question, tags = ask_claude(kind, stage, extra, tries=2, strict=False)
    key = slot if not force else f"{today}_test{now().strftime('%H%M')}"
    out = OUT / key
    out.mkdir(parents=True, exist_ok=True)
    # 通し番号（シリーズとして集めたくなるように）
    no = len(st["posted"]) + 1
    label = {"sukatto": "スカッとする話", "shuraba": "修羅場の話", "donden": "どんでん返しの話", "unlucky": "ついてない話", "naki": "泣ける話"}[kind]
    if part == "後編":
        no = st["posted"][zen_key].get("no", no - 1)
    series = f"{label} No.{no}" + (f"（No.{sequel_of}の続き）" if sequel_of else "") + (f"・{part}" if part else "")
    for i, s in enumerate(slides, 1):
        (cover(s, series, kind) if i == 1 else slide(s, None, kind)).save(out / f"{i}.jpg", quality=90)
    # 最後に「感想を聞く」1枚（いいね・コメントは最後に押されるため）＋フォローする理由（次の話が届く）
    if part == "前編":
        question = "この続き、どうなると思いますか？"
        closing = "この続き、どうなると思いますか？\n予想をコメントで教えてください。\n\n後編は今夜22時半。"
    else:
        # 2026-12-06 泣ける話（留学と母の手帳）は2.2万回でも保存・シェア0。「こういう人に送って」は泣ける話に合わない → ジャンルごとに送る相手を変える
        share = {"naki": "お母さん・お父さんに、\nこの話を送ってみてください。\n言えなかったことが、伝わるかもしれません。",
                 "donden": "最後まで読めなかった人に、\nこの話を送ってみてください。\n1枚目でオチがわかるか、試してみて。",
                 "unlucky": "最近ついてない友だちに、\nこの話を送ってあげてください。\n少しだけ、笑えるはずです。",
                 "sukatto": "同じ目にあったことがある友だちに、\nこの話を送ってあげてください。\n少しだけ、すっきりするはずです。"}.get(kind, "身近に「こういう人」がいたら、\nこの話をそっと送ってあげてください。")
        closing = question + "\nどっちか一言、コメントで。\n\n" + share
    slide(closing, "※この話はフィクションです", kind).save(out / f"{len(slides) + 1}.jpg", quality=90)
    three = 7 in slot_hours()
    h = now().hour
    nxt = "今日のお昼11時半" if h < 10 else ("今夜22時半" if h < 17 else ("明日のお昼11時半" if now().date().isoformat() >= FOUR_FROM or not three else "明日の朝7時半"))
    when = ("毎日11時半と22時半に1話ずつ" if now().date().isoformat() >= FOUR_FROM
            else "毎日7時半・11時半・22時半に1話ずつ" if three else "毎日11時半と22時半に1話ずつ")
    follow_text = ("後編は、\n今夜22時半に更新します。\nフォローしておくと、\n続きを見逃しません。" if part == "前編"
                   else "毎朝7時半に、\n1話ずつ届けます。\n\nフォローしておくと、\n通勤の1分が、\nちょっと楽しくなります。")
    when = "毎朝7時半に1話"  # 12/28 実際の投稿時間に合わせる（古い表記が残っていた）
    slide(follow_text, when, kind).save(out / f"{len(slides) + 2}.jpg", quality=90)
    caption = (f"【{series}】{slides[0]}\n\n{question} コメントで教えてね👇\n\n思い当たる人がいたら、紙ひこうきのマークでこの話を送ってみてください✈️\n\n"
               + (f"前のお話（No.{sequel_of}）は、プロフィールから読めます📌\n\n" if sequel_of else "")
               + ("【後編は今夜22時半】フォローしておくと、続きを見逃しません🔔\n\n" if part == "前編" else "")
               + ("前編は、プロフィールから読めます📌\n\n" if part == "後編" else "") + f"{when}、更新しています。続きを見逃さないように、フォローしておいてください📖\n\n"
               + "※AIで作った創作のお話です。実在の人物・団体とは関係ありません。\n\n"
               + " ".join(dict.fromkeys(tags + ["#創作", "#短編", {"sukatto": "#スカッとする話", "shuraba": "#修羅場", "donden": "#どんでん返し", "unlucky": "#ついてない話", "naki": "#泣ける話"}[kind]])))
    (out / "caption.txt").write_text(caption, encoding="utf-8")
    (out / "story.json").write_text(json.dumps({"kind": kind, "slides": slides}, ensure_ascii=False, indent=1), encoding="utf-8")
    st["pending"] = {"dir": key, "kind": kind, "part": part, "no": no}
    save_state(st)
    log("作成:", key, kind, len(slides), "枚")
    return 0


def api(method, path, tok, **params):
    params["access_token"] = tok
    r = requests.request(method, f"{API}/{path}", data=params if method == "POST" else None,
                         params=params if method == "GET" else None, timeout=60)
    if r.status_code != 200:
        raise RuntimeError(f"{path} HTTP {r.status_code}: {r.text.replace(tok, '***')[:400]}")
    return r.json()


def wait_ready(cid, tok):
    for _ in range(40):
        s = api("GET", cid, tok, fields="status_code").get("status_code")
        if s == "FINISHED":
            return
        if s == "ERROR":
            raise RuntimeError("コンテナがERROR")
        time.sleep(3)
    raise RuntimeError("コンテナが準備完了になりません")


def publish_extra(st, tok, uid):
    """手作りの投稿（st["extra"]）を指定時刻に出す。{"dir":..., "at":"YYYY-MM-DDTHH:MM", "kind":...}"""
    for e in list(st.get("extra", [])):
        at = datetime.datetime.fromisoformat(e["at"]).replace(tzinfo=now().tzinfo)
        if not (at - datetime.timedelta(minutes=15) <= now() < at + datetime.timedelta(minutes=120)):
            continue
        st["pending_saved"], st["pending"] = st.get("pending"), {"dir": e["dir"], "kind": e.get("kind", "extra"), "part": None, "no": None}
        st["extra"].remove(e)
        return True
    return False


def publish(dry=False):
    st = load_state()
    extra = False
    if not dry and st.get("extra"):
        extra = publish_extra(st, os.environ["IG_ACCESS_TOKEN"], os.environ["IG_USER_ID"])
        if extra:
            save_state(st)
    p = st.get("pending")
    if not p:
        log("pending なし"); return 0
    tok, uid = os.environ["IG_ACCESS_TOKEN"], os.environ["IG_USER_ID"]
    if not dry and not extra and not any(t - datetime.timedelta(minutes=15) <= now() < t + datetime.timedelta(minutes=120) for t in slots()):
        log("投稿予定の時刻ではありません。pending は次の枠で投稿"); return 0
    if not dry:
        latest = api("GET", f"{uid}/media", tok, fields="timestamp", limit=1).get("data", [])
        if latest:
            lt = datetime.datetime.fromisoformat(latest[0]["timestamp"].replace("+0000", "+00:00"))
            if (now() - lt).total_seconds() < MIN_GAP_SEC:
                if extra:  # 手作り投稿は戻して次の回へ
                    st.setdefault("extra", []).insert(0, {"dir": p["dir"], "at": now().strftime("%Y-%m-%dT%H:%M"), "kind": p["kind"]})
                    st["pending"] = st.pop("pending_saved", None); save_state(st)
                log("直近に投稿あり。次の回で投稿します"); return 0
    d = OUT / p["dir"]
    files = sorted(d.glob("[0-9]*.jpg"), key=lambda f: int(f.stem))
    urls = [f"{RAW}/{d.name}/{f.name}" for f in files]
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
    caption = (d / "caption.txt").read_text(encoding="utf-8")
    parent = None
    for prm in (dict(caption=caption, is_ai_generated="true"), dict(caption=caption)):
        try:
            parent = api("POST", f"{uid}/media", tok, media_type="CAROUSEL", children=",".join(children), **prm)["id"]
            break
        except RuntimeError as e:
            log("親コンテナ失敗、再試行:", str(e)[:200])
    if not parent:
        raise RuntimeError("親コンテナを作れませんでした")
    wait_ready(parent, tok)
    if dry:
        log("dry-run: コンテナ作成OK（投稿していません）", len(children), "枚"); return 0
    mid = api("POST", f"{uid}/media_publish", tok, creation_id=parent)["id"]
    link = api("GET", mid, tok, fields="permalink").get("permalink", "")
    st["posted"][p["dir"]] = {"time": now().isoformat(timespec="seconds"), "kind": p["kind"], "media_id": mid, "permalink": link,
                              "part": p.get("part"), "no": p.get("no"), "src": p.get("src")}
    st["pending"] = st.pop("pending_saved", None) if extra else None
    save_state(st)
    log("投稿完了:", link)
    return 0


if __name__ == "__main__":
    try:
        if sys.argv[1] == "build":
            sys.exit(build(force="--force" in sys.argv))
        sys.exit(publish(dry="--dry-run" in sys.argv))
    except Exception as e:
        log("失敗:", str(e)[:500])
        sys.exit(1)
