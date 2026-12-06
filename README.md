# BUCT P1 Agentic Skills

北京化工大学分站赛第一期“AI 文献阅读与学术写作”十项原始作品，以及参考文献与引用管理、LaTeX 构建与 QA 的 v2 后续版本。本仓库采用单仓库、多作品目录结构；每个目录都是独立、可安装的 Agent Skill，包含 `SKILL.md`、确定性脚本、规则或模板、`USAGE.md` 和明确标注的 synthetic 示例。

这些作品面向真实输入和动态输出合同，不包含组织方固定案例的预制答案。当前验证均为本地 synthetic 工作流、故障注入和结构检查，不代表组织方固定三案例、官方 DeepSeek Harness、基础 Agent 对照或正式成绩。

## 分类：按写作流程分三类

10 项作品、12 个目录，按写作流程分三类，顺序就是推荐的使用顺序：

| 类别 | 解决的问题 | 包含的作品 |
|---|---|---|
| 1. 读文献：把论文变成可用的证据 | 解析、翻译、做笔记、抽证据、建图谱 | 01、02、03、04、05 |
| 2. 写论文：把证据变成可读的章节 | 润色、引言与相关工作、方法与实验 | 06、08、09 |
| 3. 规范与交付：让稿件合规、能编译 | 参考文献管理、LaTeX 构建与 QA | 07、10 |

07 和 10 各有两个版本：v1 是原始版本，v2 是独立的后续版本，优先用 v2。

### 1. 读文献：把论文变成可用的证据

先把真实材料读准、证据留痕，后面的翻译、笔记和写作才有依据。

| 目录 | Skill | 用来干什么 |
|---|---|---|
| `skills/01-document-parsing` | `evidence-anchored-pdf-parsing` | 解析 PDF：多栏阅读顺序、结构、页码与 bbox 证据回链 |
| `skills/02-literature-translation` | `literature-translation` | 文献翻译：术语锁定、跨页段落对齐、双语翻译与保护 token QA |
| `skills/03-structured-notes` | `structured-literature-notes` | 结构化笔记：章节对齐、论文卡、知识点、证据锚点与冲突保留 |
| `skills/04-nanopublication` | `atomic-evidence-nanopublication` | 原子证据：原子断言、最小充分证据、JSON-LD / Turtle 四图导出 |
| `skills/05-literature-knowledge-graph` | `grounded-literature-knowledge-graph` | 文献知识图谱：双论文证据图谱、实体对齐、关系查询与稳定 ID 增量更新 |

适用场景：刚拿到一篇或几篇论文，需要先读懂、翻好、记下来，并且每句话都能回溯到原文位置。

### 2. 写论文：把证据变成可读的章节

在证据齐全的前提下写内容，不凭空发挥。

| 目录 | Skill | 用来干什么 |
|---|---|---|
| `skills/06-academic-polishing` | `academic-language-polishing` | 学术润色：最小改动、逐句修改记录、术语与语义强度守恒 |
| `skills/08-introduction-related-work` | `grounded-introduction-related-work` | 引言与相关工作：证据驱动的研究空白和贡献写作 |
| `skills/09-methods-experiments` | `grounded-methods-experiments` | 方法与实验：从代码、配置和日志形成可复核的方法与实验章节 |

适用场景：文献已经读完、证据已经整理好，现在要写引言、方法、实验，或者只润色语言。

### 3. 规范与交付：让稿件合规、能编译

最后一步是格式和构建：引用不能乱，LaTeX 必须能编译出真实的 PDF。

| 目录 | Skill | 用来干什么 |
|---|---|---|
| `skills/07-reference-management` | `reference-citation-manager` | v1：引用定位、编号连锁更新、可解释去重、格式转换与一致性检查 |
| `skills/07-reference-management-v2` | `reference-citation-manager-v2` | v2：严格两阶段决定、证据定位、六动作覆盖、APA7、DOCX 保真与真实预览 |
| `skills/10-latex-compilation` | `latex-build-qa` | v1：LaTeX 工程识别、多轮编译、根因诊断、源码与预览交付 |
| `skills/10-latex-compilation-v2` | `latex-build-qa-v2` | v2：构建期限、陈旧产物隔离、Biber / BibTeX 诊断、图形与模板 QA、真实预览验真 |

适用场景：稿子写完了，要统一引用格式、检查编号、处理参考文献，或者编译 LaTeX 工程并定位报错根因。

### 怎么挑：按任务选，不用全装

- 只有一篇 PDF 要读：先装 01，必要时再加 02 或 03。
- 要写综述 / 引言：先走 01 → 03 → 05，再用 08。
- 要整理参考文献：直接用 07 v2；不要跳过它的“先检查、再决定、最后应用”两阶段流程。
- 要交 LaTeX 稿：直接用 10 v2；先读 `discovery.json` 和构建日志，再修唯一根因。
- 不确定从哪开始：先跑各目录里明确标为 synthetic 的最小示例，确认能通，再换真实材料。

每个目录的触发条件和完整流程以各自的 `SKILL.md` 为准，具体命令、依赖和异常处理看 `USAGE.md`；不同作品的 CLI 入口不同，不要相互套用。

## 作品目录

| 目录 | Skill | 用途 | 文档 |
|---|---|---|---|
| `skills/01-document-parsing` | `evidence-anchored-pdf-parsing` | 多栏 PDF 阅读顺序、结构解析、页码与 bbox 证据回链 | [使用说明](skills/01-document-parsing/USAGE.md) |
| `skills/02-literature-translation` | `literature-translation` | 术语锁定、跨页段落对齐、双语翻译与保护 token QA | [使用说明](skills/02-literature-translation/USAGE.md) |
| `skills/03-structured-notes` | `structured-literature-notes` | 章节对齐、论文卡、知识点、证据锚点与冲突保留 | [使用说明](skills/03-structured-notes/USAGE.md) |
| `skills/04-nanopublication` | `atomic-evidence-nanopublication` | 原子断言、最小充分证据、JSON-LD/Turtle 四图导出 | [使用说明](skills/04-nanopublication/USAGE.md) |
| `skills/05-literature-knowledge-graph` | `grounded-literature-knowledge-graph` | 双论文证据图谱、实体对齐、关系查询与稳定 ID 增量更新 | [使用说明](skills/05-literature-knowledge-graph/USAGE.md) |
| `skills/06-academic-polishing` | `academic-language-polishing` | 最小学术润色、逐句修改记录、术语与语义强度守恒 | [使用说明](skills/06-academic-polishing/USAGE.md) |
| `skills/07-reference-management` | `reference-citation-manager` | 原始 v1：引用定位、编号连锁更新、可解释去重、格式转换与一致性检查 | [使用说明](skills/07-reference-management/USAGE.md) |
| `skills/07-reference-management-v2` | `reference-citation-manager-v2` | 独立 v2：严格两阶段决定、证据定位、六动作覆盖、APA7、DOCX 保真与真实预览 | [使用说明](skills/07-reference-management-v2/USAGE.md) · [调研](docs/07-reference-management-v2-github-research.md) · [验证](docs/07-reference-management-v2-validation.md) |
| `skills/08-introduction-related-work` | `grounded-introduction-related-work` | 证据驱动的引言、相关工作、研究空白和贡献写作 | [使用说明](skills/08-introduction-related-work/USAGE.md) |
| `skills/09-methods-experiments` | `grounded-methods-experiments` | 从代码、配置和日志形成可复核的方法与实验章节 | [使用说明](skills/09-methods-experiments/USAGE.md) |
| `skills/10-latex-compilation` | `latex-build-qa` | 原始 v1：LaTeX 工程识别、多轮编译、根因诊断、源码与预览交付 | [使用说明](skills/10-latex-compilation/USAGE.md) |
| `skills/10-latex-compilation-v2` | `latex-build-qa-v2` | 独立 v2：构建期限、陈旧产物隔离、Biber/BibTeX 诊断、图形与模板 QA、真实预览验真 | [使用说明](skills/10-latex-compilation-v2/USAGE.md) · [调研](docs/10-latex-compilation-v2-github-research.md) · [验证](docs/10-latex-compilation-v2-validation.md) |

## 安装与使用

> 本仓库没有插件市场或一键安装命令。不要照抄其他仓库的 `plugin install` / `npx skills add`，本仓库的安装方式就是下面这种：克隆后，把需要的作品目录整个复制到 Agent 的 skill 加载目录。

### 1. 克隆仓库

```bash
git clone https://github.com/Lhkbg/buct-p1-agentic-skills.git
cd buct-p1-agentic-skills
```

### 2. 把作品目录整个复制过去

关键就一条：**整个目录原样复制，保留 `SKILL.md` 及其相对资源结构**，不要只拷一个 `SKILL.md`，也不要改名、不要把不同作品的脚本混在一起。

以 01 为例：

```bash
# Claude Code（用户级）
cp -r skills/01-document-parsing ~/.claude/skills/

# 只装当前项目（Claude Code / Cursor 等支持项目级 skills 时）
cp -r skills/01-document-parsing .claude/skills/
```

不同 Agent 的 skill 加载目录不一样，先以你用的 Agent 自己的文档为准，常见位置如下：

| Agent | 用户级（所有项目都能用） | 项目级（只对当前项目生效） |
|---|---|---|
| Claude Code | `~/.claude/skills/<作品目录>/` | `<项目>/.claude/skills/<作品目录>/` |
| Codex | `~/.codex/skills/<作品目录>/` | `<项目>/.codex/skills/<作品目录>/` |
| Cursor | `~/.cursor/skills/<作品目录>/` | `<项目>/.cursor/skills/<作品目录>/` |
| 其他 Agent | 按该 Agent 的 skill 文档放 | 同上 |

官方评测安装位置和输入输出合同以赛事说明为准；上面是日常自用的通用写法，评测时以赛事说明为准。

装完检查一下，目录里应该至少有这些：

```
01-document-parsing/
  SKILL.md
  USAGE.md
  scripts/
  examples/
  references/   # 部分作品有 rules/，以实际目录为准
```

### 3. 装依赖（按作品来，不用全装）

通用依赖：Python 3。其他依赖只装你要用的那个作品需要的，具体以各目录的 `USAGE.md` 和 `references/dependencies.md` 为准：

| 作品 | 额外依赖 |
|---|---|
| 01 PDF 解析 | Poppler（`pdftoppm` 等）；OCR 可选，需要 Tesseract，中文一般用 `chi_sim+eng`，先用 `tesseract --list-langs` 确认装没装。没有 Tesseract 也不影响解析原生文本，只会把无文本页标为 partial。 |
| 07 v2 参考文献管理 | DOCX 真实预览默认调用本机 LibreOffice / `soffice` 与 `pdftoppm`；缺工具会记为 partial，不伪造预览。 |
| 10 v2 LaTeX 构建 | 真实 TeX 引擎、宏包、字体、Biber / BibTeX、渲染器；缺编译器、宏包或字体时分别报告 `failed` / `partial`，不要为通过编译删功能。 |
| 其他作品 | 按各自 `USAGE.md` 的依赖说明装。 |

### 4. 先跑合成示例，再跑真实材料

每个目录里都有明确标为 synthetic 的最小示例，先跑它，确认环境和命令能通。

以 01 为例：

```bash
export SKILL_DIR=$PWD/skills/01-document-parsing
python3 "$SKILL_DIR/examples/synthetic/make_input.py" ./synthetic-input
python3 "$SKILL_DIR/scripts/run_case.py" \
  --input-dir ./synthetic-input --work-dir ./synthetic-work \
  --output-dir ./synthetic-output --ocr never
```

跑通的标志：`result.json` 里 `case_id=synthetic-example-001`，证据锚点都对得上。合成示例只说明接口，不是正式案例结果。

### 5. 正式运行

1. 阅读该目录的 `SKILL.md` 了解触发条件与工作流，阅读 `USAGE.md` 获取具体命令、依赖、输入输出和异常处理。不同作品的 CLI 入口不同，不应相互套用。
2. 正式运行通常读取 `/input/case.json`、`/input/task.md`、实际材料和动态 `output_contract`，工作文件位于 `/app/work`，最终可编辑产物和 `result.json` 位于 `/app/output`。具体字段与辅助命令以各作品文档为准。

### 更新与卸载

更新：

```bash
cd buct-p1-agentic-skills
git pull
# 再把更新后的作品目录整个复制过去，覆盖旧的
cp -r skills/01-document-parsing ~/.claude/skills/
```

卸载：直接删掉对应 Agent skill 目录下的那个作品目录即可，不用改其他文件。

### 常见问题

**装完 Agent 没反应？**
先确认三点：目录是整个复制过去的、`SKILL.md` 在目录根部、Agent 重启或重新加载了 skills。再看该作品 `SKILL.md` 开头的触发条件，你的任务是否真的符合它（比如 10 只在有 `.tex`、`.bib`、模板或编译错误时才跑，纯文本润色不要走它）。

**能不能只拷 `SKILL.md`？**
不能。脚本、规则、模板和示例都在相对路径下，只拷一个文件会跑不起来。

**能不能把 07 v1 和 v2 都装上？**
可以，但它们是两个独立目录、两个独立 skill（`reference-citation-manager` 与 `reference-citation-manager-v2`），不要合并成一个目录。用的时候明确说用 v2。

## 验证与证据

- `docs/` 保存每项作品的 GitHub 同类项目调研、许可证与采用说明，以及实际验证记录。
- 各作品中的 `NOTICE.md`（如提供）记录第三方方法归因；未复制或捆绑未获许可的上游代码。
- 自动 QA 主要验证结构、字面一致、证据定位和运行合同，不能替代科学语义复核。
- 各作品尚未通过本仓库证明官方三案例效果、相对基础 Agent 的质量/效率增益或正式得分。

## 许可与发布状态

本仓库暂未选择开源许可证；在未添加许可证前，不授予超出 GitHub 服务条款的复制、修改或再分发许可。公开仓库用于作品展示与评审。赛事提交状态不以本仓库为准。
