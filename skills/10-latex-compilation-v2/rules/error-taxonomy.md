# 错误分类、定位与处置规则

构建脚本不自动猜测语义修复。它给出分类、文件、行号、证据、根因/级联标记，Agent 读源码后做最小编辑。

| 类别 | 常见日志证据 | 首选根因检查 | 禁止的误修 |
|---|---|---|---|
| `missing_compiler` | 工具查找失败 | 检查指定引擎和 PATH；保留源码与 failed 记录 | 伪造 PDF、改用旧 PDF |
| `missing_package` / `missing_class` | `File 'x.sty/cls' not found` | 查实际 `\usepackage`/documentclass、模板随附文件和发行版 | 删除仍被命令使用的包；下载不明代码 |
| `missing_file` / `missing_input` | 缺 `.tex`、图片、Bib 或 include | 沿主文件相对路径和工程图查名字/大小写 | 新建空文件冒充材料 |
| `undefined_control_sequence` | `! Undefined control sequence` + `l.N` | 查首个命令拼写、定义和宏包加载顺序 | 修后续由它引起的每个错误 |
| `syntax_error` | 缺 `$`/括号、runaway、扫描命令结束 | 查最早未闭合环境与分隔符 | 在文件尾盲目补多个括号 |
| `undefined_reference` | Reference `key` undefined | 查可达 `\label`、重复标签和多轮状态 | 把 `??` 改成硬编码号码 |
| `undefined_citation` | Citation key undefined、Bib 日志 | 查 `.bib` key、资源路径和 BibTeX/Biber | 虚构书目或删掉科学引用 |
| `duplicate_label` | multiply defined / 静态图冲突 | 只改冲突标签及对应引用 | 全局批量重命名无关标签 |
| `overfull_box` | Overfull box + 尺寸/行区间 | 看实际表格、公式、段落和版心 | 全局缩小字体/表格掩盖 |
| `underfull_box` | Underfull box | 结合视觉预览判断是否影响质量 | 把所有 warning 当致命错误 |
| `missing_font` / `missing_glyph` | 字体未找到、Missing character | 查引擎、字体、编码与模板许可 | 擅自替换字符或科学符号 |
| `rerun_required` | Rerun to get cross-references | 比较 aux/bbl/toc 状态后再跑 | 状态不变仍无限循环 |
| `template_required_field` / `template_field_conflict` | 最终字段为空、占位或有效定义冲突 | 以最后定义为当前值，回材料查真实值；冲突需人工确认 | 填示例作者、单位、资助信息 |
| `missing_graphics` / `graphics_placeholder_mode` | 字面图片不存在；graphicx draft/demo | 按引擎 cwd、graphicspath 和扩展名查资源并看预览 | 把占位矩形当科学图 |
| `timeout` / `invalid_pdf` | 进程达到期限；pdfinfo/pdftoppm 验真失败 | 保留部分日志和结构化失败，检查剩余期限与真实文件 | 交付前一轮 PDF 或仅有签名的伪 PDF |
| `resume_input_drift` | case、task 或输入清单变化 | 用新 work/output 初始化，使来源与构建字节一致 | 用新输入哈希描述旧构建 |

## 根因优先级

1. 工具不存在/超时等运行错误与 TeX 日志错误分开记录。
2. 在同一轮日志中，首个非引用、非溢出的致命错误标为唯一 primary；后续致命错误标为 cascade candidate。修 primary 后必须新编译，不在旧日志上连续修级联。
3. 未定义引用、未定义文献和溢出即使不导致引擎非零退出，也进入独立 QA；它们不会伪装成首个 TeX fatal，但会阻止最终 `success`。
4. `file:line` 和 `l.N` 是引擎位置。缺包时 TeX 常报告下一 token，扫描错误可能无行号；只有在当前源文件中唯一匹配被引用包/命令时，脚本才推断真实引用行，并设置 `line_confidence=unique_source_reference_inferred`，同时保留 `engine_line`。无唯一匹配则保留 null/引擎值和不确定性。

## 多轮停止条件

- 每轮使用 `-halt-on-error -file-line-error -no-shell-escape -recorder`。
- 首轮后按 `.aux`/`.bcf` 选择 BibTeX/Biber；记录其真实返回码和日志。
- aux/bbl/bcf/toc/out/lof/lot 的组合 SHA-256 稳定、无未解析项且无 rerun 请求时收敛。
- 同一未解析集合在稳定辅助状态下重复出现时，以 `partial` 停止；达到 1–12 轮中的设定上限也以 `partial` 停止。
- 每次构建开始清理带所有权标记的 `work/build`；每个 TeX pass 前删除预期 PDF/log，同时保留本轮所需 aux。最终失败不得交付前一轮 PDF；历史日志在不同 `run_NNN` 中保留。
- TeX、Bib 和渲染共享整案单调时钟期限，默认总上限 900 秒并预留结果写入时间；期限耗尽时停止启动新进程，写结构化超时记录。
