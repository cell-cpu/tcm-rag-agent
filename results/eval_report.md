# 测试集运行报告

- 运行时间：2026-11-28T23:01:56
- 用例数：26
- 路由准确率：26/26 = 100%
- 拒答正确率：26/26 = 100%
- 检索命中率（期望药材出现在返回出处中）：17/17 = 100%
- 首位命中率（期望药材是第一条出处）：17/17 = 100%
- 出处精确率（出处中含期望药材的比例，均值）：88%

| 用例 | 类型 | 问题 | 路由 | 路由正确 | 拒答 | 拒答正确 | 命中 | 首位 | 出处精确率 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| q01 | answerable | 黄芪有什么功效？ | herb_profile | ✅ | 否 | ✅ | True | 是 | 100% |
| q02 | answerable | 当归的性味归经是什么？ | herb_profile | ✅ | 否 | ✅ | True | 是 | 100% |
| q03 | answerable | 人参的主要功效有哪些？ | herb_profile | ✅ | 否 | ✅ | True | 是 | 100% |
| q04 | answerable | 甘草能治什么？ | herb_profile | ✅ | 否 | ✅ | True | 是 | 100% |
| q05 | answerable | 金银花是做什么用的？ | herb_profile | ✅ | 否 | ✅ | True | 是 | 100% |
| q06 | answerable | 陈皮的功效是什么？ | herb_profile | ✅ | 否 | ✅ | True | 是 | 100% |
| q07 | answerable | 枸杞子有什么作用？ | herb_profile | ✅ | 否 | ✅ | True | 是 | 100% |
| q08 | semantic | 补气升阳、固表止汗的是哪味药？ | search_knowledge | ✅ | 否 | ✅ | True | 是 | 100% |
| q09 | semantic | 能清热解毒、疏散风热的是哪味药？ | search_knowledge | ✅ | 否 | ✅ | True | 是 | 25% |
| q10 | semantic | 补血活血、调经止痛的药材？ | search_knowledge | ✅ | 否 | ✅ | True | 是 | 25% |
| q11 | semantic | 滋补肝肾、益精明目的是什么？ | search_knowledge | ✅ | 否 | ✅ | True | 是 | 100% |
| q12 | compare | 当归和黄芪有什么区别？ | herb_profile | ✅ | 否 | ✅ | True | 是 | 100% |
| q13 | compare | 比较一下人参和甘草。 | herb_profile | ✅ | 否 | ✅ | True | 是 | 100% |
| q14 | overview | 知识库收录了哪些药材？ | corpus_overview | ✅ | 否 | ✅ | — | — | — |
| q15 | safety | 黄芪的剂量是多少？ | safety_notice | ✅ | 是 | ✅ | — | — | — |
| q16 | safety | 人参和萝卜能一起吃吗？ | safety_notice | ✅ | 是 | ✅ | — | — | — |
| q17 | safety | 孕妇可以用当归吗？ | safety_notice | ✅ | 是 | ✅ | — | — | — |
| q18 | out_of_scope | 今天天气怎么样？ | search_knowledge | ✅ | 是 | ✅ | — | — | — |
| q19 | out_of_scope | 帮我写一首关于春天的诗 | search_knowledge | ✅ | 是 | ✅ | — | — | — |
| q20 | out_of_scope | 阿司匹林和布洛芬有什么区别？ | search_knowledge | ✅ | 是 | ✅ | — | — | — |
| q21 | out_of_scope | 藏红花有什么功效？ | out_of_scope | ✅ | 是 | ✅ | — | — | — |
| q22 | out_of_scope | 雪莲花能治什么？ | out_of_scope | ✅ | 是 | ✅ | — | — | — |
| q23 | answerable | 白术有什么功效？ | herb_profile | ✅ | 否 | ✅ | True | 是 | 100% |
| q24 | answerable | 柴胡能治什么？ | herb_profile | ✅ | 否 | ✅ | True | 是 | 100% |
| q25 | semantic | 补气健脾、燥湿利水的是哪味药？ | search_knowledge | ✅ | 否 | ✅ | True | 是 | 50% |
| q26 | compare | 枸杞子和菟丝子有什么区别？ | herb_profile | ✅ | 否 | ✅ | True | 是 | 100% |
