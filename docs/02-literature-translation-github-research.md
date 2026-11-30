# GitHub 同类项目真实调研与取舍

调研时间：2026-11-30（UTC）。目标是为北化“文献翻译”Skill 选择可复用的方法，而非捆绑重型翻译软件或复制代码。

## 核验方法与实际证据

1. 通过公开 Web 搜索结果定位三个仓库，再读取其 `README`；仓库主页无需登录的公开内容由检索结果及 raw 文件交叉确认。
2. 实际执行 `git ls-remote https://github.com/<owner>/<repo>.git HEAD`，分别取得下列 40 位 commit SHA。下表是**本次调研时的 HEAD 快照**，不是声称其为永久“最新版”；commit 日期未由本次命令取得，故不写。
3. 实际读取三个项目的主要 README。对 `PDFMathTranslate` 和 `bilingual_book_maker`，还在上述 SHA 上成功取得并阅读 `LICENSE`；Ebook Translator 的 GPL-3.0 LICENSE 在所列 SHA 上也成功取得并阅读。MIT/LICENSE 内容确认授权类型；AGPL/GPL 首行确认许可证版本，未做法律意见。
4. 曾尝试 shallow clone 以做进一步源码审计，但 GitHub 连接返回 503，未成功。因此本报告是公开文档、许可证与 HEAD 级调研，**不声称完整源码审计、性能比较或安全审计**。部分 commit 固定 README 的网络请求也出现 TLS 失败；成功案例如上，未成功的项目不伪称读取了该固定版本 README。

## 项目概览

| 项目 | 公开 URL | 本次核验 HEAD | License 核验 | 实际读到的相关方法 |
|---|---|---|---|---|
| PDFMathTranslate | https://github.com/PDFMathTranslate/PDFMathTranslate | [`cb227ec519b4ec0c5ed957f27b799a7d22c9aac3`](https://github.com/PDFMathTranslate/PDFMathTranslate/commit/cb227ec519b4ec0c5ed957f27b799a7d22c9aac3) | **AGPL-3.0**；[固定 commit LICENSE](https://github.com/PDFMathTranslate/PDFMathTranslate/blob/cb227ec519b4ec0c5ed957f27b799a7d22c9aac3/LICENSE) 的首行是 GNU AFFERO GENERAL PUBLIC LICENSE Version 3，仓库检索结果也标注 AGPL-3.0 | 科研 PDF 保留 layout、公式、图表、目录和注释；OCR 路径归案组段落、连接换行和软连字符，保持独立公式/表格不动；README 明示扫描/行内公式识别风险 |
| Bilingual Book Maker | https://github.com/yihong0618/bilingual_book_maker | [`86b88166a306a41227fe5ef9594a56c62e56343f`](https://github.com/yihong0618/bilingual_book_maker/commit/86b88166a306a41227fe5ef9594a56c62e56343f) | **MIT**；[固定 commit LICENSE](https://github.com/yihong0618/bilingual_book_maker/blob/86b88166a306a41227fe5ef9594a56c62e56343f/LICENSE) 首行及授权段确认为 MIT | EPUB/TXT/MD/SRT/PDF 双语文档；session 上下文与 handoff；`--glossary` 明确 pin 译名，auto glossary 默认 off；`--resume` 与中断临时输出 |
| Ebook Translator (Calibre Plugin) | https://github.com/bookfere/Ebook-Translator-Calibre-Plugin | [`250967fc4fcabe8b762f5b7b9f0a2302d3a3e87c`](https://github.com/bookfere/Ebook-Translator-Calibre-Plugin/commit/250967fc4fcabe8b762f5b7b9f0a2302d3a3e87c) | **GPL-3.0**；[固定 commit LICENSE](https://github.com/bookfere/Ebook-Translator-Calibre-Plugin/blob/250967fc4fcabe8b762f5b7b9f0a2302d3a3e87c/LICENSE) 首行是 GNU GENERAL PUBLIC LICENSE Version 3，README 亦指向该许可 | Advanced/Batch 两种模式，多电子书并行；缓存已翻译内容，请求失败/网络中断后不需重译；依赖 Calibre 格式生态 |

## 逐项分析与本 Skill 采用

### 1. PDFMathTranslate：版面对象保护与 OCR 边界

README 的核心价值是科研 PDF 中普通文字与公式、图表、注释的区别处理；技术章节还描述 OCR words 重组成段、软换行/软连字符连接，以及对白底扫描之外和行内公式的限制。

**择优采用：**

- 把公式、图表编号、题注、表头等视作有独立定位的对象，而不是把 PDF 抽成整页字符串后自由翻译。
- 跨页合并必须由原始块与页面证据支撑，软连字符只在判断为排版换行时修复。
- OCR 可靠性不是默认事实；扫描页、行内公式和混合文本层进入 uncertainty，最终字面量从保护映射恢复而非重打。
- 保留双语回查，但本 Skill 的主交付选择可编辑 JSON/Markdown，不声称复刻原 PDF 排版。

**没有采用：**安装其完整排版/模型/OCR 软件栈、GUI、翻译服务或复制其 AGPL 代码。官方 Harness 的目标是通用 Skill，且 900 秒/固定资源下不能让重型隐式依赖成为前提。

### 2. Bilingual Book Maker：锁词、跨窗口交接与可恢复执行

README 明确提示 pinned term 必须是可接受的译法；session handoff 能保持上下文，auto glossary 依赖模型自报且默认关闭。文档还提供 resume 和中断产物。

**择优采用：**

- 每批携带 locked glossary，上下文压缩只压缩叙事交接，不压缩掉锁词表。
- 自动抽取的新词先为 `candidate`，依据充分才 `locked`；不因为模型自报而自动提升为确定译名。
- 以 segment ID 对比 source/translation 的差集进行续译；checkpoint 保留已成功段，避免重复。
- 将“术语 pin 必须真正执行”具体化为逐段 target 检查、forbidden 变体、全篇回扫与 change_records，而不只是 prompt 里的提示。

**没有采用：**内置 LLM 供应商、密钥管理、EPUB 依赖或其自动词表策略；本 Skill 由平台 Agent 翻译，脚本不发起模型请求。MIT 代码没有被复制，因此也无需附带其代码。

### 3. Ebook Translator：缓存恢复与批处理隔离

README 直接记载翻译缓存可在请求失败/网络中断后避免重译，且不同书的处理互不干扰。

**择优采用：**

- 将故障恢复从“重新开始全文”改为按稳定 ID 的增量 checkpoint。
- 每个段独立记录状态，批次失败不覆盖已确认段；本文献任务不引入多书并行的不必要复杂度。
- 把可恢复性与覆盖率检查结合：不是缓存对象存在就算完成，还要检查 source/translation ID 集合相同。

**没有采用：**Calibre 插件/UI、48 种格式转换、多引擎框架或 GPL 源码。科研 PDF 的公式/引用/跨栏语义问题不能仅靠通用电子书缓存解决。

## 综合设计取舍

最终采用轻量、独立实现的 Agent 工作流，而非 fork 其中任一项目：

1. **两层对齐：**物理块 ID + 逻辑段 ID，跨页 `raw_fragments` 可逆，覆盖标题/正文/图注/表头。
2. **显式术语账：**candidate/locked/rejected、aliases、scope、evidence；全篇锁定与 forbidden 回扫。
3. **可恢复语境交接：**每批带必要上下文与完整锁词，ID 差集续译。
4. **字面保护：**公式、数字/单位、引用等唯一 token → 对账 → raw 精确恢复。
5. **确定性 QA：**缺失/额外/重复段、术语漂移、数字/单位/公式/引用、否定/限定/关系报警、跨页 provenance，以及 case/合同/status guard。
6. **双语可核验：**每段 Source/Translation、页/段/块定位、translation_basis、术语账；自动检查与人工语义复核明确分开。

选择这些方法的依据是三者文档中已被实际读取的能力及其与本题差距的互补关系，**不是实测证明本 Skill 比它们质量高或速度快**。正式增益只能由平台固定案例的基础 Agent/Skill Agent 对照得出；本次没有运行官方案例。

## 许可证处理说明

本提交的三个 Python 脚本、规则和资源均在本任务中独立编写，没有复制或修改上述项目源码，也未 vendor 其二进制/模型，因此没有把 AGPL-3.0、MIT 或 GPL-3.0 项目变成运行依赖。这里仅引用方法思想与公开文档链接；若后续改为复制代码、分发插件或链接其组件，必须重新评估对应许可证义务，不能用本说明代替合规审查。
