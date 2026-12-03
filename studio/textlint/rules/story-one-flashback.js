// 時間を戻すのは「その○日前。」の1回だけ。2回目の回想を指摘する
const re = /([0-9０-９一二三四五六七八九十百何数]+)(日|週間|か月|ヶ月|カ月|年|時間)前|あの日|思い出[すしさ]|昔の|当時/;
module.exports = function (context) {
  const { Syntax, RuleError, report, getSource } = context;
  return {
    [Syntax.Document](node) {
      let n = 0;
      for (const p of node.children.filter((c) => c.type === Syntax.Paragraph)) {
        const m = getSource(p).match(re);
        if (m && ++n === 2) {
          report(p, new RuleError(`2回目の回想（${m[0]}）です。時間を戻すのは1回だけ`));
          return;
        }
      }
    },
  };
};
