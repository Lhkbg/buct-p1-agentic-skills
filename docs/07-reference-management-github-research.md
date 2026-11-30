# GitHub 同类项目真实调研

调研日期：2026-11-30。范围为 BibTeX/RIS/CSL、文献去重、稳定 citekey 与引用一致性。通过 web_search 阅读 GitHub 项目页、LICENSE 页和项目文档摘要；没有克隆、复制或再发布这些项目的代码/样式。尝试 `web_fetch` 读取 GitHub API/raw 文件时返回读取失败，沙箱内直连 API 又发生 TLS 握手超时，因此**没有获得可核验的 commit SHA**；下表不把 `main/master` 分支名冒充 commit。该限制不妨碍许可证层面“只借鉴方法、不捆绑代码”的合规结论，但意味着本报告不是对某一固定提交的代码审计。

## 项目对比

| 项目与 URL | License 与证据 | commit | 优点 | 局限/风险 | 本 Skill 采用与优化 |
|---|---|---|---|---|---|
| [JabRef/jabref](https://github.com/JabRef/jabref)；[重复检测开发需求](https://devdocs.jabref.org/requirements/duplicate-detection.html)；[用户文档](https://docs.jabref.org/finding-sorting-and-cleaning-entries/findduplicates) | **MIT**，[GitHub LICENSE](https://github.com/JabRef/jabref/blob/main/LICENSE) 摘要明确标示 MIT | 未可靠取得 | 成熟 BibTeX/BibLaTeX 管理；重复检测结合编辑距离、字段和 DOI；开发文档要求兼容相关 entry type，而非只比字符串 | 编辑距离本身会误并同作者或扩展版本；完整桌面应用不适合作为轻量 Skill 依赖 | 采用“规范化 DOI/arXiv + 题名相似度 + 作者重叠 + 年份/卷页冲突”的多信号候选。优化为候选与决定分离，所有 merge/reject/defer 留理由，会议/期刊扩展版默认不合并且保留冲突字段 |
| [retorquere/zotero-better-bibtex](https://github.com/retorquere/zotero-better-bibtex) | **MIT**，[GitHub LICENSE](https://github.com/retorquere/zotero-better-bibtex/blob/master/LICENSE) 摘要明确标示 MIT；未采用第三方网页中相互矛盾的 GPL 说法 | 未可靠取得 | 自动 citekey 防冲突、可固定 key、自动导出；项目页明确强调生成 key 时考虑全库已有 key，减少随机破坏 | 主要面向 Zotero/LaTeX；key 稳定不等于正文数字顺序、图表注和附录同步；自动重生成 key 可能破坏外部引用 | 保留原始 entry ID 作为审计锚点；合并时记录 remove→keep 别名；输出 BibTeX/RIS。优化为按修改后全文首次出现位置重排数字，并记录 old→new number map，而不是用不稳定 key 代替同步 |
| [citation-style-language/styles](https://github.com/citation-style-language/styles)；[CSL 项目](https://citationstyles.org/) | **CC BY-SA 3.0 Unported**，[项目页](https://github.com/citation-style-language/styles) 与 [IEEE 样式示例](https://github.com/citation-style-language/styles/blob/master/ieee.csl) 均标明该许可 | 未可靠取得 | 大量独立/dependent CSL 样式；样式与文献数据分离，复用性和社区覆盖强 | 完整 CSL 渲染需要处理器和样式版本；直接再发布样式须署名、相同方式共享；dependent style 不是完整格式定义 | 借鉴“样式与条目分离”的接口，统一内部字段后输出 GB/T 7714—2015/APA 7。**未复制或捆绑任何 CSL 文件**，故本提交没有再发布 CC BY-SA 样式；也不声称是完整 CSL 引擎。后续若加入样式文件，必须同时保留作者/项目署名、许可和来源并提供相同许可 |
| [sciunto-org/python-bibtexparser](https://github.com/sciunto-org/python-bibtexparser)；[官方文档](https://bibtexparser.readthedocs.io/) | 官方文档标为 **LGPL v3**；包索引另显示 LGPL-3.0-or-later/BSD 组件差异，未逐文件核验，故不据此复制代码 | 未可靠取得 | 广泛使用的 Python BibTeX 解析/写出器；v1/v2 API、可定制 middleware、容错和保留原始输入能力成熟 | 引入依赖需处理版本、LGPL 义务和不同 API；容错解析可能把坏输入静默变成部分库，不适合无审计运行 | 采用“解析与规范字段模型分离、同时提供 writer”的设计；提交内使用自写标准库扫描器以做到零依赖，未复制其源码。优化为 UTF-8/括号/字段诊断、无有效记录即失败、原库逐字节快照和解析问题台账 |

## 合规处置

1. 本提交所有 Python、Markdown、JSON 示例均在本任务内编写，没有复制上述项目的代码、CSL XML、测试语料或图标，因此未触发其源码/样式再发布条款。
2. 方法层面的 DOI 规范化、相似度候选、稳定 ID、样式与数据分离不属于对上述许可文本的规避声明；本报告只说明实际采取的“零复制、零捆绑”措施，不提供法律意见。
3. `GITHUB_URL.txt` 保持 `PENDING_USER_PUBLIC_GITHUB_URL`，未创建、提交或公开任何仓库。
4. 若维护者以后改用 python-bibtexparser，应固定版本、保留 LGPL 许可/版权通知并提供对应源码或安装来源；若捆绑 CSL styles，应增加 CSL 项目与具体样式作者署名、CC BY-SA 3.0 文本和修改说明。

## 调研转化为可测试能力

- JabRef 类多信号候选 → 合成例同时产生 3 个候选；1 个预印本/正式版 merge，2 个会议相关候选 reject，另有未决定候选 partial 测试。
- Better BibTeX 类稳定锚点 → 示例插入、删除和移动后仍由 `adaptive2024` 等 ID 回溯；正文 `[2]→[1]`、新增正式版 `[2]`、附录同步为 `[1]`。
- CSL 类数据/样式分离 → 同一内部条目可输出 GB/T、APA、BibTeX、RIS；本测试实际检查 RIS 回读为 3 条且 DOI 保留。
- 解析容错与审计平衡 → 非 UTF-8 坏库返回 failed；未在线查询时只能得到 `syntax_valid_not_online_verified`，不声称来源真实。
