// 1枚目に具体的な数字か「セリフ」が入っているか（12/3の分析：伸びた話の1枚目はほぼ全部これがある）
module.exports = function (context) {
  const { Syntax, RuleError, report, getSource } = context;
  return {
    [Syntax.Document](node) {
      const first = node.children.find((c) => c.type === Syntax.Paragraph);
      if (!first) return;
      const t = getSource(first);
      const num = /[0-9０-９]|[一二三四五六七八九十百千万]+(円|年|日|人|枚|回|件|分|時|歳|通|本|個|冊|万|億|キロ|メートル)/.test(t);
      const quote = /「[^」]+」/.test(t);
      if (!num && !quote) {
        report(first, new RuleError("1枚目に具体的な数字かセリフ（「」）がありません。指が止まりにくい1枚目です"));
      }
    },
  };
};
