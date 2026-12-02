# 第十题 v2 真实验证报告

日期：2026-12-02 UTC。版本：`2.0.0`。全部测试均为自编 **synthetic** 工程，`official_test=false`。未访问组织方固定案例、白板或官方 DeepSeek Harness，未运行基础 Agent 对照，不声称官方通过、评分或相对增益。

## 独立复核命令

在 `submission/` 下执行：

```bash
python scripts/test_synthetic.py --artifacts /tmp/latex-v2-main-final-synthetic
python scripts/test_regressions.py --output /tmp/latex-v2-main-final-regressions.json
python scripts/test_real_integration.py --output /tmp/latex-v2-main-real-integration.json
python scripts/check_skill.py
```

## 结果汇总

| 套件 | 通过 | 失败 | 跳过 | 证据 |
|---|---:|---:|---:|---|
| 原有端到端/修复/复现基线 | 10 | 0 | 0 | `synthetic-test-results.json` |
| 17 个审计领域回归 | 24 | 0 | 0 | `regression-test-results.json` |
| 无 mock 的真实 TeX 集成 | 10 | 0 | 0 | `real-integration-results.json` |
| 资源与静态检查 | pass | — | — | 最终 dry-run 记录另行保存 |

合计 44 项测试断言场景全部通过、0 跳过；其中真实集成套件逐项调用 `run_case.py` 和实际 TeX/Bib 子进程，不以 helper 或 mock 结果代替编译。测试数量不是官方分数。

## 实测环境

- pdfTeX 3.141592653-2.6-1.40.25，TeX Live 2023/Debian。
- BibTeX 0.99d，Biber 2.19。
- Python 3.12.4；`pdfinfo`、`pdftoppm` 可用。
- 正常工程三轮 pdfLaTeX、一次 BibTeX 后收敛；QA errors=0。
- 正常工程最终 PDF SHA-256：`78a1741c9ad700476f20e26be1ecea2869f909c927a6c67ac45c01cd5f10baa9`；首页 PNG SHA-256：`34ac24afa5329cbd90e04b65823c782fd77f05e9aa8749c2964705490bec900e`。
- 两个隔离 work/output、相同 fixed epoch 的 PDF 字节一致；原引擎哈希和 trailer-ID-only 规范化记录保留。
- 选定真实日志见 `logs/normal-build-report.json`、`logs/normal-pass-03.tex.log` 和 `logs/normal-bibtex.console.log`。

## 真实集成覆盖

1. 直接 `file:line` 未定义命令定位为唯一根因，后续 fatal 不取代它。
2. 第一轮真实生成 PDF、BibTeX 成功、第二轮因自编 BST 产生的 `.bbl` 失败；最终不发布 PDF/PNG，也不保留 logs 中的候选 PDF。
3. 圆括号 BibTeX 条目真实编译、引用解析和 PDF/PNG 验真。
4. biblatex/Biber 的 `\autocite`、`\parencite`、`\textcite` 三条目真实构建，静态计数为 3。
5. Biber 缺条目为 partial，同时有静态、TeX 日志和 Biber 证据。
6. 宏生成重复标签即使引擎/PDF 成功，案例仍为 partial。
7. graphicx demo 缺图即使产生占位 PDF，案例仍为 partial。
8. 自动识别大写 `MAIN.TEX` 并真实编译。
9. `required_artifacts=['result.json']` 的干净工程成功，当前结果被验真。
10. resume 时 task/input 漂移返回输入错误，旧 PDF/PNG 不再作为当前预览。

## 与评分维度的对应边界

- **实际效果与可靠体验：** 上述真实测试直接支持构建、诊断、交付和异常路径的实现质量，但仅限合成覆盖范围。
- **使用增益与创新增益：** 本轮没有官方基础 Agent 对照，不能据此给出 15 分质量增益、5 分效率增益或创新得分的实证结论。
- **生态贡献：** 包内含使用说明、运行合同、错误分类、检查清单、最小示例、资源检查和三套测试；外部 review 保存调研与证据。
- **复现：** fixed-epoch 同环境同输入的两路径测试支持该合成工程的 PDF 字节一致，不外推到所有引擎、加密 PDF、字体或复杂模板。

## 已知限制

1. 实测集中于 pdfLaTeX、article、BibTeX/Biber；未新增 XeLaTeX、LuaLaTeX、xeCJK/ctex 或复杂期刊模板实测。
2. 静态解析不是完整 TeX 宏展开器；动态 label/cite/include/graphics 和非 UTF-8 工程仍需人工确认。
3. 数字 token 变化仅提示核对，不能证明科学数值或公式语义正确；PNG 默认首页，不能据此声称所有页面均已视觉检查。
4. 整案期限通过控制流、mock 和一个真实短超时验证，未进行 900 秒 soak test。
5. `pdfinfo` 与 `pdftoppm` 均缺失时只能做签名级 PDF 检查，结果会明确记录该限制。
6. v1 保留不变；v2 的正式发布与赛事状态以 GitHub commit 和赛事 attempt 回读为准。旧 attempt 的 JudgeUnavailable 字段冲突不用于推断本次缺陷原因。
