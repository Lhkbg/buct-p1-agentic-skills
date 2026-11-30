# GitHub 同类项目调研（先于实现）

调研日期：2026-11-30。先通过 `web_search(location=global)` 检索并逐项阅读 GitHub 项目页、README/许可证页面、文档页面和相关 issue/discussion 的返回文本，再决定本题的独立实现。检索词覆盖了 “PDF parsing layout reading order tables formulas OCR”、各仓库的 LICENSE、`prov/bbox`、`middle.json/content_list.json`、TEI coordinates 和 Agent Skill。

## 访问证据与边界

- 实际搜索命中的三个主项目为 `docling-project/docling`、`opendatalab/MinerU`、`kermitt2/grobid`（现页面重定向/组织名为 `grobidOrg/grobid`）。
- 阅读对象包括下方逐项列出的真实 URL；记录仅基于实际返回内容，不把推测写成事实。
- 为了获取 commit 并进一步阅读源码，尝试了 `git clone --depth 1 --filter=blob:none --no-checkout` 和后续 `git ls-remote`，目标均在 `/tmp/buct-p1-01-research/`。直接网络访问超时，两条命令分别以 exit 137 被运行器终止；没有形成可检出的源码树。`web_fetch` 对 GitHub/raw/API 也返回提取失败。因此 **commit 均标为“未能核验”**，不杜撰哈希。
- 因为没有完成源码checkout，本交付没有复制任何上游代码、模型或权重；借鉴限于公开文档展示的输出设计、任务边界和已报告问题。许可证不明绝不足以支持复制；MinerU 的附加条件许可证也明确按“不复制”处理。

## 1. Docling

- 项目：https://github.com/docling-project/docling
- 已读入口/材料：
  - README：https://github.com/docling-project/docling/blob/main/README.md
  - LICENSE：https://github.com/docling-project/docling/blob/main/LICENSE
  - 格式支持：https://docling-project.github.io/docling/usage/supported_formats/
  - provenance 相关真实 issue：https://github.com/docling-project/docling/issues/3473
  - 复杂版面阅读顺序问题：https://github.com/docling-project/docling/issues/570
  - 原生 PDF 文本可能出现 `<!-- image -->` 的问题：https://github.com/docling-project/docling/issues/3002
  - OCR/合并行问题反馈：https://github.com/docling-project/docling/discussions/64
- commit：未能核验（原因见上）。
- 许可证：仓库 LICENSE 返回文本明确为 **MIT License**，Copyright The Docling Contributors。
- 适用能力：README/检索结果描述统一 `DoclingDocument`，高级 PDF 理解涵盖版面、阅读顺序、表格结构、代码、公式及图像分类；格式页说明统一表示可导出多种格式。`prov.page_no`、`prov.bbox` 的真实使用/问题记录说明结构化定位是实际接口，而非纯文本导出。
- 局限：复杂或 layered PDF 的阅读顺序仍可能错误；文本后端问题、OCR 首尾行遗漏、表格跨列行重复都有实际反馈。这否定了“使用大模型/完整管线就无需人工视觉复核”的假设。
- 本题采用：采用**统一结构 + provenance** 的输出思想，每行/块保留页码、bbox、来源文本与运行状态；`document.json` 为事实源，Markdown/JSONL 为可编辑或加工视图。
- 本题优化/不采用：不引入神经版面模型和大依赖，而用 Poppler 原生线框和可解释 gutter 规则；对复杂表格、OCR、阅读顺序风险显式 `partial/uncertainty`，要求渲染复核。

## 2. MinerU

- 项目：https://github.com/opendatalab/MinerU
- 已读入口/材料：
  - README：https://github.com/opendatalab/MinerU/blob/master/README.md
  - 当前 LICENSE：https://github.com/opendatalab/MinerU/blob/master/LICENSE.md
  - 文档解析说明：https://github.com/opendatalab/mineru/blob/master/docs/en/usage/file_parse.md
  - Agent Skill：https://github.com/opendatalab/MinerU/blob/master/skills/mineru/SKILL.md
  - `middle.json` / `content_list.json` 的实际说明：https://github.com/opendatalab/MinerU/discussions/4581
  - 两者数量/分段差异反馈：https://github.com/opendatalab/MinerU/issues/4557
  - 空 Markdown 输出反馈：https://github.com/opendatalab/MinerU/issues/2243
- commit：未能核验。
- 许可证：当前仓库检索文本称其为 **“MinerU Open Source License, based on Apache 2.0 with additional conditions”**；LICENSE 页面还含商业使用及收入条件文字。搜索结果中另有旧 issue 讨论 AGPL，不能替代当前许可证判断。本题以当前 LICENSE 页面为准，记录其附加条件，**没有把它误写成普通 Apache-2.0，也没有复制代码**。
- 适用能力：README/Skill 明确面向复杂 PDF/Office、OCR、表格、公式和复杂版面；Agent Skill 覆盖 reading/parsing/OCR/search/inspecting/citing。实际 discussion 说明 `middle.json` 的 `para_blocks` 是较丰富分块数据，`content_list.json` 是其简化视图。
- 局限：中间层与简化内容项可能数量不同；空输出等实际问题仍需要暴露，而非只看命令是否结束。复杂模型的部署、许可证及语言数据也不适合本题 900 秒/三个案例的轻量默认路径。
- 本题采用：采用**丰富证据中间层 + 简化可编辑视图** 的分层，即 `document.json` 与 `document.md/blocks.jsonl/tables.json`；采用 Skill 的“解析、检查、引用”完整闭环。
- 本题优化/不采用：原生文字优先，OCR 只补空页；将失败页、空输出和 OCR 不可用写进状态与不确定性，而不是生成貌似成功的空 Markdown。没有捆绑 MinerU 模型、代码或配置。

## 3. GROBID

- 当前项目：https://github.com/grobidOrg/grobid
- 原组织入口（许可证搜索仍可命中）：https://github.com/kermitt2/grobid
- 已读入口/材料：
  - README：https://github.com/grobidOrg/grobid/blob/master/Readme.md
  - LICENSE：https://github.com/grobidOrg/grobid/blob/master/LICENSE （搜索结果也命中 https://github.com/kermitt2/grobid/blob/master/LICENSE）
  - 项目导论：https://grobid.readthedocs.io/en/latest/Introduction/
  - 坐标说明入口：https://grobid.readthedocs.io/en/latest/References/
  - 客户端坐标参数的实际问题：https://github.com/grobidOrg/grobid-client-python/issues/18
  - 图像坐标缺失问题：https://github.com/grobidOrg/grobid/issues/893
- commit：未能核验。
- 许可证：LICENSE 返回文本明确 **Apache License, Version 2.0**；构建和源码文件搜索结果也有 Apache-2.0 头部。
- 适用能力：README/导论明确把学术 PDF 转为结构化 TEI XML，覆盖 header extraction、full text structuring、参考文献与 PDF coordinates；客户端生态可调用 REST 服务。
- 局限：坐标参数/不同元素坐标支持存在实际差异；TEI/机器学习服务对于本题的轻量、无网络默认路径偏重；参考文献结构化并不意味着能补造缺失书目信息，也不能自动保证公式与复杂表格可核验。
- 本题采用：采用学术文献特化的 **章节/参考文献识别 + 可选坐标定位** 思想；References 标题后按编号切块，原文、页码、bbox 同步保留。
- 本题优化/不采用：不运行 Java/模型服务，不调用 Crossref 补全，不编造 DOI；参考文献定位失败时保留原文块和不确定性。

## 综合取舍

三个项目分别贡献了可核验结构、分层输出/Agent闭环、学术章节与参考文献视角，但本题真正的独立突破是**基于原生坐标、跨栏分隔带与中央栏沟约束的两栏阅读顺序**。所有算法、状态机、OCR降级、输入契约发现及证据校验脚本均在本交付中独立实现。必要的精简归因另见 `submission/NOTICE.md`；未核验的 commit、未测的官方效果和扫描 OCR 成功率均不作声明。
