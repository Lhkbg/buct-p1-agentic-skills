# BUCT P1 Agentic Skills

北京化工大学分站赛第一期“AI 文献阅读与学术写作”十项原始作品，以及参考文献与引用管理、LaTeX 构建与 QA 的 v2 后续版本。本仓库采用单仓库、多作品目录结构；每个目录都是独立、可安装的 Agent Skill，包含 `SKILL.md`、确定性脚本、规则或模板、`USAGE.md` 和明确标注的 synthetic 示例。

这些作品面向真实输入和动态输出合同，不包含组织方固定案例的预制答案。当前验证均为本地 synthetic 工作流、故障注入和结构检查，不代表组织方固定三案例、官方 DeepSeek Harness、基础 Agent 对照或正式成绩。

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

1. 克隆仓库并选择所需作品：

   ```bash
   git clone https://github.com/Lhkbg/buct-p1-agentic-skills.git
   cd buct-p1-agentic-skills
   ```

2. 将对应的 `skills/<作品目录>` 整体安装到 Agent 的 Skill 加载目录；目录应保留 `SKILL.md` 及其相对资源结构。官方评测安装位置和输入输出合同以赛事说明为准。
3. 阅读该目录的 `SKILL.md` 了解触发条件与工作流，阅读 `USAGE.md` 获取具体命令、依赖、输入输出和异常处理。不同作品的 CLI 入口不同，不应相互套用。
4. 先运行目录内明确标为 synthetic 的最小示例，再用于真实材料。示例只说明接口，不是正式案例结果。
5. 正式运行通常读取 `/input/case.json`、`/input/task.md`、实际材料和动态 `output_contract`，工作文件位于 `/app/work`，最终可编辑产物和 `result.json` 位于 `/app/output`。具体字段与辅助命令以各作品文档为准。

## 验证与证据

- `docs/` 保存每项作品的 GitHub 同类项目调研、许可证与采用说明，以及实际验证记录。
- 各作品中的 `NOTICE.md`（如提供）记录第三方方法归因；未复制或捆绑未获许可的上游代码。
- 自动 QA 主要验证结构、字面一致、证据定位和运行合同，不能替代科学语义复核。
- 各作品尚未通过本仓库证明官方三案例效果、相对基础 Agent 的质量/效率增益或正式得分。

## 许可与发布状态

本仓库暂未选择开源许可证；在未添加许可证前，不授予超出 GitHub 服务条款的复制、修改或再分发许可。公开仓库用于作品展示与评审。赛事提交状态不以本仓库为准。
