// 安っぽい煽り言葉・AIっぽい決まり文句
const WORDS = ["なんと", "まさかの", "衝撃の", "驚くべき", "驚愕", "なのだ。", "という話", "言うまでもなく", "重要なのは", "と言えるでしょう", "ではないでしょうか", "まさに", "想像もしていなかった", "誰も予想しなかった"];
module.exports = function (context) {
  const { Syntax, RuleError, report, getSource } = context;
  return {
    [Syntax.Paragraph](node) {
      const t = getSource(node);
      for (const w of WORDS) {
        const i = t.indexOf(w);
        if (i >= 0) report(node, new RuleError(`煽り言葉「${w}」は使わない。出来事で見せる`, { padding: context.locator.range([i, i + w.length]) }));
      }
    },
  };
};
