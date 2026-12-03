// 登場人物（私を除く）は3人まで。4人目が出た枚で指摘する
const ROLES = ["元夫","元妻","義母","義父","義姉","義妹","義兄","義弟","姑","舅","夫","妻","息子","娘","母","父","兄","姉","弟","妹","祖母","祖父","孫","叔母","叔父","伯母","伯父","いとこ",
  "社長","副社長","専務","常務","部長","課長","係長","主任","上司","同僚","後輩","先輩","新人","派遣さん","取引先","営業","店長","店員","客","常連",
  "ママ友","隣人","隣の奥さん","管理人","理事長","会長","大家","担任","先生","校長","教頭","友人","親友","彼氏","彼女","婚約者","元カレ","元カノ","医者","看護師","警備員","運転手"];
const re = new RegExp(ROLES.sort((a, b) => b.length - a.length).join("|"), "g");
module.exports = function (context) {
  const { Syntax, RuleError, report, getSource } = context;
  return {
    [Syntax.Document](node) {
      const seen = new Set();
      for (const p of node.children.filter((c) => c.type === Syntax.Paragraph)) {
        for (const m of getSource(p).replace(/「[^」]*」/g, "").match(re) || []) {
          if (!seen.has(m)) {
            seen.add(m);
            if (seen.size === 4) {
              report(p, new RuleError(`登場人物が4人目（${m}）になりました。私のほかは3人まで（${[...seen].join("・")}）`));
              return;
            }
          }
        }
      }
    },
  };
};
