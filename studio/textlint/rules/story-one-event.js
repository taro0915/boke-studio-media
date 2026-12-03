// 1枚に文は1つ（＝出来事は1つ）。「」の外で文が2つ以上ある枚を指摘する
module.exports = function (context) {
  const { Syntax, RuleError, report, getSource } = context;
  return {
    [Syntax.Paragraph](node) {
      const outside = getSource(node).replace(/「[^」]*」/g, "「」").replace(/[。！？!?…]+「」/g, "「」").replace(/[。！？!?…]+$/, "");
      const n = (outside.match(/[。！？!?]/g) || []).length;
      if (n >= 1) report(node, new RuleError("1枚に文が2つ以上あります。1枚1文・出来事は1つにする"));
    },
  };
};
