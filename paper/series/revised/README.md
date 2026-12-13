# GAWorld 第 13、01 篇修订稿

2026 年 12 月 13 日　·　中英文研究手稿　·　[初版论文集](../README.md)

| 篇目 | 中文 | English | 可编辑原稿 |
|---|---|---|---|
| 13　同一个人，不同的人生 | [中文 PDF](../../../output/pdf/GAWorld-revised/13-zh.pdf) | [English PDF](../../../output/pdf/GAWorld-revised/13-en.pdf) | [中文](13/zh.md) · [English](13/en.md) |
| 01　社会边缘性与生成式智能体的创造力 | [中文 PDF](../../../output/pdf/GAWorld-revised/01-zh.pdf) | [English PDF](../../../output/pdf/GAWorld-revised/01-en.pdf) | [中文](01/zh.md) · [English](01/en.md) |

[下载四份 PDF、Markdown、XeLaTeX、矢量图、匿名数据和复算脚本](../../../output/pdf/GAWorld-13-01-revised.zip)

## 第 13 篇　提前培训会让谁错过资格？

初版比较 20 种事件顺序，并对全部排列做了方差分解。修订稿以每份档案的 720 种排列为基础，只交换相邻事件。对每一种事件，比较时固定同一居民和其余四个年份。两边都合格时，至多多领一年的收益。若过早审核使人错过门槛，损失可能持续多年。

- 第 2 页给出跨越门槛的余额区间和结余差的闭式解。第 3 页用 60,000 对与培训有关的交换分解差额，并用其余 120,000 对检验结余不变的预测。
- 第 4 页将复审日期与给付起点分开。第 5 页检验收益额如何改变次序的方差占比。
- 事件各出现一次，排列等权，参数未经现实项目校准。不同排列重复使用相同档案。结论适用于这个简化年度模型。

## 第 01 篇　经历改变了哪些输入，评分又测到了什么？

修订保留原协议检验，使用既有 384 份答卷和两轮评分重新分析，未生成新答卷。综合分在 359 份答卷上等于新颖性平均分。半年后，小众文化的两项分差大小相同、方向相反。取较低分或等权平均会得到不同的综合结果。

- 第 3 页并列原检验与精确计算。表 1 使用原协议的合并重抽区间，图 1 的区间固定每层人数。表中 p 值经过多重比较校正，图中区间为单项区间。
- 第 4 页逐项区分可见的早期记录与当前状态，报告四种经历从第 12 月到第 18 月的分差变化。第 5 页拆分新颖性与可用性。
- 一个社区、同一类模型后端和每种情境一次作答限制了外推。对合成作品的评分无法检验真人的心理变化。

## Reading the revisions

Paper 13 compares adjacent events within a fixed profile. The timing of reassessment relative to the arrival of income changes which residents qualify. All comparisons concern a finite annual model with equal weight on each order.

Paper 01 traces differences in the information visible to agents and in the marks that determine their scores. The original tests are retained alongside exact calculations and exploratory checks. The same answers were reanalysed. No new responses were generated.

The archive includes a bilingual replication guide. Running `python replicate.py` from the extracted folder reproduces the numerical checks offline with Python 3.12 and NumPy. The supplied data omit profile text, individual responses and private logs.
