"""朝のニュース解説カルーセルの描画（1080x1350）。news_cloud.py から使う。"""
from PIL import Image, ImageDraw, ImageFont
import os
import re

W, H = 1080, 1350
NAVY = (18, 38, 74)
ACCENT = (232, 92, 52)
INK = (30, 30, 34)
GREY = (110, 114, 122)
BG = (250, 248, 244)
CARD = (255, 255, 255)
F = "/usr/share/fonts/opentype/noto/NotoSansCJK-{}.ttc"
JP = 0  # ttc 内の JP は index 0


_FALLBACK = {"Black": "Bold", "Medium": "Regular", "Bold": "Regular"}


def font(w, s):
    # GitHub Actions の fonts-noto-cjk には Regular と Bold しかない
    while not os.path.exists(F.format(w)) and w in _FALLBACK:
        w = _FALLBACK[w]
    return ImageFont.truetype(F.format(w), s, index=JP)


TOK = re.compile(r"[0-9A-Za-z,.＝]+(?:[年月日円銭度時%]|品目)*|.", re.S)


def wrap(draw, text, fnt, width):
    lines, cur = [], ""
    for ch in TOK.findall(text):
        if ch == "\n":
            lines.append(cur); cur = ""; continue
        if draw.textlength(cur + ch, font=fnt) > width:
            # 句読点・閉じ括弧を行頭に置かない
            if ch[0] in "、。）」』！？ー":
                cur += ch; lines.append(cur); cur = ""; continue
            lines.append(cur); cur = ch
        else:
            cur += ch
    if cur:
        lines.append(cur)
    return lines


def block(draw, x, y, text, fnt, width, color, gap):
    for ln in wrap(draw, text, fnt, width):
        draw.text((x, y), ln, font=fnt, fill=color)
        y += fnt.size + gap
    return y


def header(draw, date):
    draw.rectangle([0, 0, W, 120], fill=NAVY)
    draw.text((60, 34), "朝7時の3分ニュース", font=font("Bold", 46), fill=(255, 255, 255))
    tw = draw.textlength(date, font=font("Medium", 36))
    draw.text((W - 60 - tw, 42), date, font=font("Medium", 36), fill=(200, 210, 230))


def cover(date, items, out):
    im = Image.new("RGB", (W, H), BG); d = ImageDraw.Draw(im)
    header(d, date)
    d.text((60, 200), "今朝おさえる", font=font("Bold", 64), fill=INK)
    d.text((60, 285), "3つのニュース", font=font("Black", 96), fill=NAVY)
    y = 470
    for i, (tag, title) in enumerate(items, 1):
        d.rounded_rectangle([60, y, W - 60, y + 225], radius=24, fill=CARD, outline=(225, 222, 215), width=3)
        d.ellipse([95, y + 62, 195, y + 162], fill=ACCENT)
        n = str(i); nw = d.textlength(n, font=font("Black", 60))
        d.text((145 - nw / 2, y + 69), n, font=font("Black", 60), fill=(255, 255, 255))
        d.text((230, y + 40), tag, font=font("Bold", 32), fill=ACCENT)
        block(d, 230, y + 85, title, font("Bold", 46), W - 60 - 230 - 30, INK, 8)
        y += 255
    d.text((60, H - 95), "→ スワイプで1本30秒", font=font("Bold", 40), fill=GREY)
    im.save(out, quality=95)


def story(date, no, tag, title, what, why, src, out):
    im = Image.new("RGB", (W, H), BG); d = ImageDraw.Draw(im)
    header(d, date)
    d.text((60, 165), f"{no} / 3　{tag}", font=font("Bold", 36), fill=ACCENT)
    y = block(d, 60, 225, title, font("Black", 70), W - 120, NAVY, 14) + 30
    d.rounded_rectangle([60, y, W - 60, y + 2], radius=1, fill=(220, 216, 208)); y += 35
    d.text((60, y), "何があった？", font=font("Bold", 38), fill=GREY); y += 62
    y = block(d, 60, y, what, font("Regular", 42), W - 120, INK, 18) + 30
    # 自分にどう関係？の帯
    lines = wrap(d, why, font("Bold", 42), W - 120 - 70)
    bh = 95 + len(lines) * 60 + 20
    d.rounded_rectangle([60, y, W - 60, y + bh], radius=24, fill=(255, 238, 230))
    d.text((95, y + 28), "くらしへの影響", font=font("Bold", 36), fill=ACCENT)
    yy = y + 90
    for ln in lines:
        d.text((95, yy), ln, font=font("Bold", 42), fill=INK); yy += 60
    block(d, 60, H - 110, "出典：" + src, font("Regular", 28), W - 120, GREY, 6)
    im.save(out, quality=95)


def ending(date, out):
    im = Image.new("RGB", (W, H), BG); d = ImageDraw.Draw(im)
    header(d, date)
    d.text((60, 300), "毎朝7時に", font=font("Bold", 70), fill=INK)
    d.text((60, 395), "3分でわかる", font=font("Black", 100), fill=NAVY)
    d.text((60, 520), "ニュースを届けます", font=font("Bold", 70), fill=INK)
    y = 700
    for t in ["・政治の言い合いはしません", "・数字と出典は必ずのせます", "・「自分にどう関係？」を一言で"]:
        d.text((60, y), t, font=font("Medium", 46), fill=INK); y += 80
    d.rounded_rectangle([60, 1030, W - 60, 1180], radius=30, fill=ACCENT)
    t = "保存して、あとで見返す"
    tw = d.textlength(t, font=font("Black", 56))
    d.text(((W - tw) / 2, 1070), t, font=font("Black", 56), fill=(255, 255, 255))
    im.save(out, quality=95)


