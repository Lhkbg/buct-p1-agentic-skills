# GitHub 同类项目真实调研

调研日期：2026-11-30。通过 GitHub REST API 获取仓库元数据、默认分支最新提交和固定提交的递归文件树，再读取该提交下的 README、许可证及与功能直接相关的源文件。以下 commit 均为 API 返回的完整 SHA，而不是根据网页印象填写。实现时未克隆或复制这些项目的代码。

## 总览

| 项目与固定版本 | 许可证（已在该提交核实） | 调研文件 | 与本题的关系 |
|---|---|---|---|
| [binary-husky/gpt_academic](https://github.com/binary-husky/gpt_academic)，[`d6bde0fa54373309bd05823a49bda8da019d2c77`](https://github.com/binary-husky/gpt_academic/commit/d6bde0fa54373309bd05823a49bda8da019d2c77) | GPL-3.0（`LICENSE` 为 GNU GPL v3 全文） | [`latex_polish.md`](https://github.com/binary-husky/gpt_academic/blob/d6bde0fa54373309bd05823a49bda8da019d2c77/docs/features/academic/latex_polish.md)、[`Latex_Project_Polish.py`](https://github.com/binary-husky/gpt_academic/blob/d6bde0fa54373309bd05823a49bda8da019d2c77/crazy_functions/Latex_Project_Polish.py) | 学术 LaTeX 全文润色、格式保护、长文切块 |
| [chrisjbryant/errant](https://github.com/chrisjbryant/errant)，[`2840b84cf15c6a1d3f04e9d316aea1aa716e6000`](https://github.com/chrisjbryant/errant/commit/2840b84cf15c6a1d3f04e9d316aea1aa716e6000) | MIT（`LICENSE.md`，Copyright 2023 Christopher Bryant, Mariano Felice） | [`README.md`](https://github.com/chrisjbryant/errant/blob/2840b84cf15c6a1d3f04e9d316aea1aa716e6000/README.md)、[`alignment.py`](https://github.com/chrisjbryant/errant/blob/2840b84cf15c6a1d3f04e9d316aea1aa716e6000/errant/alignment.py) | 原改句对齐、最小编辑抽取、语法错误类型 |
| [trpelka/Terminology-consistency-checker](https://github.com/trpelka/Terminology-consistency-checker)，[`fd398b6e6a28bac3300e3ebb799fa560d529e107`](https://github.com/trpelka/Terminology-consistency-checker/commit/fd398b6e6a28bac3300e3ebb799fa560d529e107) | **未发现许可证**；API `license=null`，固定树中没有 LICENSE | [`README.md`](https://github.com/trpelka/Terminology-consistency-checker/blob/fd398b6e6a28bac3300e3ebb799fa560d529e107/README.md)、[`terminology checker`](https://github.com/trpelka/Terminology-consistency-checker/blob/fd398b6e6a28bac3300e3ebb799fa560d529e107/terminology%20checker) | 批准译法缺失与多个译名变体回扫 |
| [Unbabel/COMET](https://github.com/Unbabel/COMET)，[`da61b810ea06f67bbd5d96031f55082167a16e80`](https://github.com/Unbabel/COMET/commit/da61b810ea06f67bbd5d96031f55082167a16e80) | 代码 Apache-2.0（`LICENSE`）；**模型另受各自许可证约束**，`LICENSE.models.md` 列出多种 CC-BY-NC-SA 等 | [`README.md`](https://github.com/Unbabel/COMET/blob/da61b810ea06f67bbd5d96031f55082167a16e80/README.md)、[`LICENSE.models.md`](https://github.com/Unbabel/COMET/blob/da61b810ea06f67bbd5d96031f55082167a16e80/LICENSE.models.md) | 翻译质量、语义保持和可解释 QA 的邻近方案 |

## 1. GPT Academic

**实际观察。** 该项目提供中英文 LaTeX 项目润色/纠错，源文件拆成约 1024 token 的片段，按原顺序合并，另存 `.polish.tex`，提示中要求不修改 `\section`、`\cite`、公式等。文档明确建议保留原文件并可生成高亮对比 PDF。

**优点。** 面向真实学术工作流；保护 LaTeX 结构；切块、并发、顺序合并适合长项目；原文件不被覆盖。

**不足。** 片段提示的“保持原意/不要修改 LaTeX”是软约束，没有本题要求的逐句台账、数字/单位/引用多重集合核验、限定强度守恒和合同字段检查。独立并发切块还缺少跨块术语/缩写状态；其文档也把编译错误作为可能失败。它不是语义等价的证明。

**采用与优化。** 采用“原文只读、长文按完整块切分、按顺序合并、保留 diff”的工程思想，但没有采用其代码或提示文本。优化为：切块携带全局术语表/缩写状态；受保护 token 与全篇覆盖由独立标准库脚本验证；合并后增加跨章回扫；每句都保留原改文/类型/理由。

**许可处理。** GPL-3.0 具有 copyleft 义务。本交付未复制其 Python、提示句或文档段落，仅总结公开功能并独立实现，因此没有引入 GPL 代码或许可证文本；保留来源链接与版本供复核。

## 2. ERRANT

**实际观察。** ERRANT v3.0.2 README 明确给出原句—改句对齐、M2 编辑标注、noop、错误类型和评估流程；API 支持 Damerau–Levenshtein 对齐、编辑合并和 `min=True` 最小编辑。实现使用 spaCy、RapidFuzz 等依赖。

**优点。** 编辑不是泛泛评分，而是可定位的替换/插入/删除；noop 让“不需要改”成为显式结果；错误分类与评估机制成熟。

**不足。** 重点是英文语法纠错，而非中英文学术语体和跨章术语；语法对齐本身不知道 `may → proves` 会改变主张。spaCy 英文模型等依赖也不适合本题要求轻量、通用、可离线的运行资源。编辑数量少并不保证语义保持。

**采用与优化。** 采用“原改对齐、显式 no-op、修改类型、最小差异”的设计理念；独立使用标准库 `difflib` 生成 unified diff，并要求每句都有 `none` 或具体类型。增加 ERRANT 不负责的限定词、因果/相关、否定、条件、量词、数字/单位、公式、引用和图表保护；没有引入其语法分类代码或 M2 数据。

**许可处理。** MIT 允许复制/修改但要求保留版权与许可声明。本交付未复制其源代码，因此没有需要随代码保留的第三方 MIT 正文；仍注明项目与固定版本。若未来引入 ERRANT，必须附带其 LICENSE.md 并披露 spaCy 模型等附加依赖。

## 3. Terminology-consistency-checker

**实际观察。** 该轻量脚本先判断源术语是否出现，再检查目标批准译法是否缺失，并对人工维护的变体列表报告 `INCONSISTENT`。README 主动说明大小写不敏感子串匹配、无词形变化理解、变体表手工维护等局限。

**优点。** 输入/输出简单；将“源文确实出现的概念”和“目标批准译法”联系起来；多译名变体回扫直接对应术语漂移问题。

**不足。** 子串匹配存在边界和变形误报；批准译法“至少出现一次”不足以保证每次一致；不会发现表外术语；没有与逐句修改、首次缩写或运行合同联动。

**采用与优化。** 采用“源文概念触发 + 批准译法 + 已知变体回扫”的抽象检查思路，重新实现 ASCII 词界/CJK 子串匹配、同一源术语冲突译法检测、同语言规范词出现次数下降检测和缩写冲突检查。仍未声称理解专业词形或领域语义。

**许可处理。** 固定提交中没有许可证，不能据此假定开源或获得复制授权。本交付没有复制其示例、代码或 README 文本，仅记录功能观察和局限；独立代码采用自己的通用数据结构。若以后要移植其代码，必须先取得作者许可。

## 4. COMET

**实际观察。** COMET 提供源文—译文—参考译文的神经质量评分、无参考质量估计、上下文模型以及 XCOMET 的错误区间/严重度输出。README 同时强调模型适用范围、语言覆盖、统计比较和模型许可证差异。

**优点。** 面向翻译质量评估；能辅助系统级比较；XCOMET 可给出可解释错误区间；文档明确提醒“分数不是普适语义证明”的解释边界。

**不足。** 依赖模型下载、深度学习环境和语言覆盖，不能保证科学数字/引用字面守恒；通用翻译得分不替代逐句最小编辑和来源映射。无参考 QE 也不会自动知道作者要保留的限定强度。

**采用与优化。** 本交付不集成 COMET，只采用其“独立第二通道审校、错误定位、限制透明”的 QA 思路，设计改后回读/回译与人工复核，并与确定性检查分开记录。不生成虚构 COMET 分数，不声称获得统计或对照增益。

**许可处理。** 未复制 Apache-2.0 代码，也未下载或捆绑模型。未来若加入代码须履行 Apache-2.0 声明义务；模型必须逐个核对 Hub 许可证，尤其 CC-BY-NC-SA 的非商业与同方式共享限制，不能用代码许可证替代模型许可证。

## 合规结论与净新增点

四个项目全部只有概念层面的借鉴，提交脚本为独立 Python 标准库实现，无第三方源码、模型、权重、测试集或许可证文本被捆绑，因此没有引入第三方再分发组件。本题 Skill 的组合新增点是：

1. 完整稿与逐句（含 no-op）原改文/类型/理由的严格顺序覆盖检查；
2. 限定强度等五类语义锚点回读，配保守词汇警报而非伪自动判等价；
3. 数字单位、公式、引用、图表指向的字面多重集合保护；
4. 术语/缩写全篇台账与冲突披露；
5. 原 `output_contract` 全字段保存、case_id 和可核验结果合同检查；
6. 长文跨块状态及重复运行无新错误即不变。

这些是工程设计与检查范围的组合，不构成已证明的质量提升。真实效果仍需平台固定案例和相同条件对照验证。
