# 第十题 v2：成熟项目调研与技术取舍

调研日期：2026-12-02（UTC）。本轮先调研后实施，未复制上游代码、模板、样式或测试。v1 已研究 LaTeX-Workshop、Tectonic 和 Texlab；本轮补充构建控制、执行证据、静态诊断、日志归一化、源码差异和交付打包方法。下列“采用”均指独立实现设计思想，不表示引入对应依赖。

## 调研结果

| 项目 | 实际查阅来源 | 上游文档所述方法 | v2 采用与不采用 |
|---|---|---|---|
| latexmk | [项目页](https://www.cantab.net/users/johncollins/latexmk/)、[CTAN 手册](https://ctan.math.utah.edu/ctan/tex-archive/support/latexmk/latexmk.txt) | 从 `.fls`、`.log`、`.aux` 获取依赖；`-norc` 隔离配置；有界重复构建；最终引用状态与依赖处理分开 | 保留直接引擎/Bib 循环、`.fls` 依赖哈希、辅助状态收敛与最终引用 QA；不把 latexmk 设为硬依赖，不执行项目 rc 或自定义命令，不在源目录运行清理 |
| arara | [官方仓库](https://gitlab.com/islandoftex/arara)、[概念](https://islandoftex.gitlab.io/arara/manual/concepts/)、[CLI](https://islandoftex.gitlab.io/arara/manual/cli/)、[日志](https://islandoftex.gitlab.io/arara/manual/logging/) | 任务计划、超时、最大循环、每任务日志和退出类别；safe mode 不是完整沙箱 | 采用结构化 argv/cwd/返回码/时长/期限证据；不执行文档内任意指令、自定义规则或 Java/MVEL 代码 |
| ChkTeX | [Overleaf 仓库](https://github.com/overleaf/chktex)、[项目页](https://www.nongnu.org/chktex/)、[手册](https://www.nongnu.org/chktex/ChkTeX.pdf) | 文件/行/列/规则编号的静态诊断；上游明确警告其可能误报和漏报 | 将静态检查定位为辅助 QA，与真实编译日志分开；不为零警告自动改写公式、表格或插入抑制注释 |
| texlogsieve | [官方仓库](https://gitlab.com/lago/texlogsieve)、[README](https://gitlab.com/lago/texlogsieve/-/blob/main/README.md)、[手册](https://mirror.kumi.systems/ctan/support/texlogsieve/texlogsieve.1) | 展开换行、按页组织消息、汇总盒子/引用，并保留未知类别；fatal error 仍应查原始日志 | 保留原始日志并以独立解析器分类；不把过滤摘要当作 fatal 根因唯一证据。未新增外部可执行依赖 |
| latexdiff | [官方仓库](https://github.com/ftilmann/latexdiff)、[README](https://github.com/ftilmann/latexdiff/blob/master/README.md)、[手册](https://mirrors.ctan.org/support/latexdiff/doc/latexdiff-man.pdf) | 生成 LaTeX 可视化差异；复杂数学和宏包交互可能需要额外处理 | 以普通 unified diff、前后哈希和来源备注作为权威证据；不把 latexdiff 编译成功等同于原稿正确，也不引入额外构建链 |
| latexpand | [CTAN](https://ctan.org/pkg/latexpand)、[源码与内嵌手册](https://mirrors.ctan.org/support/latexpand/latexpand) | 展开 `\input`/`\include`，可保留来源解释；verbatim、宏参数和动态路径存在限制 | 保留可维护的多文件工程与实际引擎 `.fls`；不将展平文件作为交付稿，不自动删除所谓未引用文件 |
| arxiv-latex-cleaner | [官方仓库](https://github.com/google-research/arxiv-latex-cleaner)、[README](https://github.com/google-research/arxiv-latex-cleaner/blob/main/README.md)、[配置](https://github.com/google-research/arxiv-latex-cleaner/blob/main/cleaner_config.yaml) | 从源目录生成独立清理副本；支持删除未引用资源、合并 TeX；动态路径不能可靠解析 | 采用“原始输入—工作副本—输出快照—隔离重建”边界；不删除注释、不合并 TeX、不压缩图片、不按 arXiv 体积策略处理赛事交付 |
| snapshot | [CTAN](https://ctan.org/pkg/snapshot)、[手册](https://mirror.latigo.net/ctan/macros/latex/contrib/snapshot/snapshot.pdf) | 记录类/宏包版本；版本清单本身不会固定未来实际版本，部分文件和字体元数据不完整 | 使用实际 `.fls` 路径、文件哈希、声明版本、引擎/Bib 版本与命令共同留证；不向最终稿注入宏包，不把版本列表当作字节复现保证 |

## 对赛事约束的取舍

1. **实际效果优先于工具数量。** 直接调用真实 TeX/Bib 并交付可编辑源码，避免引入 Java、Perl、Node、Rust 或网络下载作为必要条件。
2. **收敛不等于正确。** 辅助状态稳定、最终日志无未解析引用、静态 QA、PDF 结构验真和来源记录分别检查；任一环节均不替代科学语义审查。
3. **安全默认值。** 禁用 shell escape，不执行 Makefile、rc、arara 规则或项目钩子；所有路径限制在指定输入/工作/输出树内。
4. **900 秒预算。** 采用整案单调时钟、每进程剩余时间和收尾预留，而非把多个独立超时简单相加。
5. **许可证边界。** 本轮只研究方法，未复制上游表达；未独立核验的许可证不作断言。旧版三个项目的已核验记录保留在 `NOTICE.md`。

## 未声称事项

本调研不构成官方固定案例、白板、基础 Agent 对照或分数证据；不声称上游项目的所有功能均已复现，也不声称本 Skill 已验证 XeLaTeX、LuaLaTeX、复杂 CJK 模板或所有动态 TeX 宏展开。
