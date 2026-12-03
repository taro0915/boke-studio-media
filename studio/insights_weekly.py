"""毎週の投稿分析（2026-12-03 本人の依頼「投稿の分析をして記憶して、閲覧数を増やして」）
ig_latest.json（直近の投稿の数字）を集計し、Claudeに「次から効くこと」を最大8つ書かせて studio/insights.md に保存する。
story_cloud.py は話・TOP5・名作を作る前にこのファイルを読む。"""
import json, os, statistics, datetime
from pathlib import Path

ROOT = Path(__file__).parent
rows = json.loads((ROOT / "reports" / "ig_latest.json").read_text(encoding="utf-8"))["rows"]
now = datetime.datetime.now(datetime.timezone.utc)
rows = [r for r in rows if r.get("views") and (now - datetime.datetime.fromisoformat(r["time"].replace("+0000", "+00:00"))).total_seconds() > 24 * 3600]


def jst_slot(r):
    t = datetime.datetime.fromisoformat(r["time"].replace("+0000", "+00:00")) + datetime.timedelta(hours=9)
    return f"{t.hour:02d}時台"


groups = {}
for r in rows:
    k = r.get("story_kind") or ("boke" if r.get("first_line", "").startswith("写真で一言") else "other")
    groups.setdefault(k, []).append(r)
lines = []
for k, rs in sorted(groups.items(), key=lambda x: -statistics.median([r["views"] for r in x[1]])):
    v = [r["views"] for r in rs]
    per10k = lambda key: round(sum(r.get(key) or 0 for r in rs) / max(sum(v), 1) * 10000, 1)
    lines.append(f"{k}: {len(rs)}本 中央値{int(statistics.median(v))}回 最高{max(v)}回 / 1万回あたり コメント{per10k('comments')} 保存{per10k('saved')} フォロー{per10k('follows')} プロフィール{per10k('profile_visits')}")
slot = {}
for r in rows:
    slot.setdefault(jst_slot(r), []).append(r["views"])
lines.append("時間帯: " + " / ".join(f"{s} 中央値{int(statistics.median(v))}回({len(v)}本)" for s, v in sorted(slot.items())))
top = sorted(rows, key=lambda r: -r["views"])
detail = "\n".join(f"{r['views']}回 コメント{r.get('comments')} 保存{r.get('saved')} フォロー{r.get('follows')} [{r.get('story_kind')}] {r.get('first_line')}" for r in top)
old = (ROOT / "insights.md").read_text(encoding="utf-8") if (ROOT / "insights.md").exists() else "（なし）"

prompt = f"""Instagramアカウント「1分で読める話｜毎日更新」（文字だけの話カルーセル、あるあるTOP5、名作を〇〇語で、AI人物写真の「こんな大人は嫌だ」）の、投稿後24時間以上たった投稿の数字です。
目標は閲覧数とフォローを増やすこと。

【種類ごと】
{chr(10).join(lines)}

【投稿ごと（閲覧数の多い順）】
{detail}

【前回までの学び】
{old}

この数字から言える「次の投稿で効くこと」を、最大8つ、箇条書きで書いてください。
- 1つ1行。具体的に（例：「1枚目は〇〇の形が強い：『〜』15万回、『〜』1万回」のように、根拠の数字と投稿を短く添える）。
- 数字で裏付けられないことは書かない。本数が少ないもの（2本以下）は「まだ判断できない」と書く。
- 前回までの学びで、今回の数字と合わないものは消す。合うものは残す。
- 箇条書きだけを返す。前置きや見出しは書かない。"""
import requests
if True:
    body = {"model": "claude-opus-5-5", "max_tokens": 32000, "messages": [{"role": "user", "content": prompt}]}
    r = requests.post("https://api.anthropic.com/v1/messages", timeout=300, json=body,
                      headers={"x-api-key": os.environ["ANTHROPIC_API_KEY"], "anthropic-version": "2023-06-01"})
    r.raise_for_status()
    out = "".join(c.get("text", "") for c in r.json()["content"] if c.get("type") == "text").strip()
stamp = (now + datetime.timedelta(hours=9)).strftime("%Y-%m-%d")
(ROOT / "insights.md").write_text(f"（{stamp} 更新・投稿{len(rows)}本の数字から）\n" + "\n".join(lines) + "\n\n" + out + "\n", encoding="utf-8")
print((ROOT / "insights.md").read_text(encoding="utf-8"))
