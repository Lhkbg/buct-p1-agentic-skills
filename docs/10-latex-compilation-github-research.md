# GitHub 同类项目真实调研

调研日期：2026-11-30（UTC）。通过 GitHub REST API 获取仓库元数据、默认分支当前 commit 和 license 对象，并读取对应 commit 的 README/源码/文档。下列 commit 是调研时观察值，不声称是最新永久状态。此处只研究方法；未复制上游代码、模板或测试。

## 总览

| 项目 | URL 与调研 commit | 许可证实证 | 主要优点 | 主要局限 | 本 Skill 采用并优化之处 |
|---|---|---|---|---|---|
| LaTeX-Workshop | https://github.com/James-Yu/LaTeX-Workshop · [`b0e7d024dff985d3f4047fc5f9b1f6a1b4be6b4c`](https://github.com/James-Yu/LaTeX-Workshop/commit/b0e7d024dff985d3f4047fc5f9b1f6a1b4be6b4c) | GitHub API 报告 `MIT`；[`LICENSE.txt`](https://github.com/James-Yu/LaTeX-Workshop/blob/b0e7d024dff985d3f4047fc5f9b1f6a1b4be6b4c/LICENSE.txt) | 成熟的根文件识别、构建 recipe、PDF 预览和日志问题面板；日志覆盖未定义引用、bad box、Bib 等 | 依赖 VS Code/Node 生态，不能作为轻量 headless 标准库脚本直接复用；根文件与文件栈仍是启发式；编辑器诊断不等于科研语义/交付合同 QA | 借鉴“显式/magic/结构逐级识别”和文件栈诊断；改为合同/CLI 优先、同分主文件拒绝猜测；增加根因/级联标记、原快照、合同检查和真实预览验真 |
| Tectonic | https://github.com/tectonic-typesetting/tectonic · [`d2224d9ba4185f952fd3d982eccd1f444dbdf895`](https://github.com/tectonic-typesetting/tectonic/commit/d2224d9ba4185f952fd3d982eccd1f444dbdf895) | 仓库 API 的自动 SPDX 为 `NOASSERTION`，因此进一步解码 [`LICENSE`](https://github.com/tectonic-typesetting/tectonic/blob/d2224d9ba4185f952fd3d982eccd1f444dbdf895/LICENSE)：正文明确 Tectonic 为 MIT，同时说明派生系统元素具有多种开源许可证 | 自包含引擎、bundle/cache、保留中间文件/日志、依赖规则、固定 rerun 数、untrusted 模式和 deterministic-mode 文档完整 | 当前环境没有 `tectonic`，不能假装测试；bundle 网络/缓存版本会影响复现；固定 rerun 数可能不足或空转；V2 `-Z` 明确为不稳定选项；不做公式/数值语义检查 | 采用禁用 shell escape、保留日志和依赖、显式轮次上限、固定 epoch 思路；优化为 aux/bbl 等状态哈希收敛与稳定未解析集合早停；当前实现不联网、不下载 bundle，并额外处理 pdfTeX 跨路径 trailer ID |
| Texlab | https://github.com/latex-lsp/texlab · [`e4cae29a052a81820c07b3ab544ee699134bf084`](https://github.com/latex-lsp/texlab/commit/e4cae29a052a81820c07b3ab544ee699134bf084) | GitHub API 报告 `GPL-3.0`；读取 [`LICENSE`](https://github.com/latex-lsp/texlab/blob/e4cae29a052a81820c07b3ab544ee699134bf084/LICENSE) 为 GNU GPL Version 3 | LSP 跨文件语义、build log/citation/label/grammar 诊断分层；把日志相对路径映射到根目录，并用 hint 在源码行内定位范围 | 需要 Rust/LSP 服务和编辑器客户端；诊断过滤规则可能隐藏问题；构建产物、PDF 验真、来源映射和输出合同不是其核心目标；日志行号异常仍需防御 | 采用“静态源码图 + 最终构建日志”双重 QA，以及 label/cite/Bib 分开检查；借鉴 hint 思路但只在源码唯一匹配时推断行号并标注 confidence；不静默过滤 warning，补充交付/复现闭环 |

## 1. LaTeX-Workshop：根文件和日志状态机

实际读取：

- 根文件策略：[`src/core/root.ts`](https://github.com/James-Yu/LaTeX-Workshop/blob/b0e7d024dff985d3f4047fc5f9b1f6a1b4be6b4c/src/core/root.ts) 的注释和实现依次尝试 magic comment、当前文件、已有 root、workspace；支持 `% !TEX root` 链、`\documentclass` 指标和 subfiles。
- 日志解析：[`src/parse/parser/latexlog.ts`](https://github.com/James-Yu/LaTeX-Workshop/blob/b0e7d024dff985d3f4047fc5f9b1f6a1b4be6b4c/src/parse/parser/latexlog.ts) 含错误、未定义 ref/citation、overfull/underfull、missing character 等模式，并维护 `fileStack`、`rootFile`、`insideError` 等状态。
- README 在对应 commit 明确列出自动构建（含 BibTeX）、PDF preview 和 log parser。

**评价。** 它很适合交互编辑，但本赛题要求 `/input -> /app/output`、可编辑源码、来源和失败状态，不是只把错误送到 Problems 面板。本实现没有复制其正则或 TypeScript，而是独立实现有限文件栈、直接 `file:line`/`l.N` 提取和唯一根因选择。特别增加“首个 fatal 后的是 cascade candidate”，防止 Agent 在旧日志上连续误修。

## 2. Tectonic：可重复、安全和轮次控制

实际读取：[`docs/src/v2cli/compile.md`](https://github.com/tectonic-typesetting/tectonic/blob/d2224d9ba4185f952fd3d982eccd1f444dbdf895/docs/src/v2cli/compile.md)。文档列出：

- `--keep-intermediates`、`--keep-logs`、`--makefile-rules`、`--only-cached`；
- `--reruns <count>` 是首轮之后**精确**额外轮数；
- `--untrusted` 禁用已知危险功能，shell escape 默认不启用；
- `-Z deterministic-mode` 有功能折衷，通常 `SOURCE_DATE_EPOCH` 已足够用于复现时间环境。

**评价与优化。** 不把“固定三遍”当通用收敛。本 Skill 默认最多 6 轮（允许 1–12），根据 `.aux/.bbl/.bcf/.toc/.out/.lof/.lot` 组合哈希决定停止；引用集合和辅助状态都不变时以 partial 停止。所有引擎调用显式 `-no-shell-escape`，且从不执行项目 Makefile。`-recorder` 的 `.fls` 用来记录实际依赖和哈希。当前 `tectonic=MISSING`，所以验证使用真实 pdfTeX/TeX Live，而不是声称测试过 Tectonic。

## 3. Texlab：源码语义与日志定位互补

实际读取：

- [`crates/diagnostics/src/build_log.rs`](https://github.com/latex-lsp/texlab/blob/e4cae29a052a81820c07b3ab544ee699134bf084/crates/diagnostics/src/build_log.rs) 将日志错误相对路径映射到根目录，并在存在行号/hint 时查源码范围。
- 对应 tree 中还存在 `crates/diagnostics/src/citations.rs`、`labels.rs`、`grammar/`、`chktex.rs` 和 `diagnostics_publisher.rs`，体现静态和构建诊断分工。
- README 描述跨平台 LSP；配置文档支持 diagnostics 过滤。

**评价与优化。** 本 Skill 没有引入 GPL 代码或 LSP 服务，而是独立实现可达 `\input` 图、label/ref/cite/Bib key 集合与最终日志交叉验证。TeX 对缺包经常报告下一 token 行，runaway 甚至可能没有行号；脚本只在当前源文件唯一匹配相关包/命令时推断更准确的位置，设置 `line_confidence=unique_source_reference_inferred` 并保留 `engine_line`。无法唯一匹配则不伪造精确位置。

## 许可证合规决定

1. 三个项目仅用于方法调研；提交包的 Python、正则、TeX/Bib fixture 和文档均独立编写，未复制上游源码或大量文本。
2. LaTeX-Workshop 的 MIT、Tectonic 的 MIT/派生组件说明、Texlab 的 GPL-3.0 都在 `NOTICE.md` 保留来源和边界。本包不包含 Tectonic 派生组件，因而不把那些组件许可证误写成本 Skill 的许可证。
3. 没有将 GPL 代码复制或链接进本实现，也没有借“重写”规避上游许可证；若未来复制/改编代码，需要重新履行相应 notice、源码和 copyleft 义务。
4. 未创建或公开 GitHub 仓库，未推送任何内容；`GITHUB_URL.txt` 按要求保持 `PENDING_USER_PUBLIC_GITHUB_URL`。
