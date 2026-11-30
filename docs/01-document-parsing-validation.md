# 实际验证记录

日期：2026-11-30。所有夹具、运行输出、py_compile缓存均在 `/tmp/buct-p1-01-*`；`submission/` 没有测试结果或运行输出。

## 环境与夹具

- Python 3.12；Poppler `pdftotext/pdfinfo/pdftoppm` 24.02.0。
- 当前环境 `tesseract` 不在 PATH；因此只验证了OCR不可用时的诚实降级，**没有验证OCR成功路径**。
- 测试专用 `pypdf 6.10.2` 仅用于生成加密夹具，不是 submission 运行依赖。
- 自建且明确命名的 `synthetic-two-column.pdf`：2页、双栏、页中央标题/较窄居中副标题、重复页眉页脚、章节、三行管道表格、图表题注、被拆成两行的公式与编号、两条参考文献。
- 其他夹具：1页无文字 `synthetic-blank.pdf`、非PDF字节 `corrupt.pdf`、不存在的 `absent.pdf`、密码加密的 `synthetic-encrypted.pdf`。全部是 SYNTHETIC，不是官方案例。

## 1. 语法、正常路径与重复运行

最终执行：

```bash
PYTHONPYCACHEPREFIX=/tmp/buct-p1-01-release-bytecode python3 -m py_compile \
  submission/scripts/parse_pdf.py submission/scripts/run_case.py \
  submission/scripts/finalize_result.py submission/examples/synthetic/make_input.py

python3 submission/scripts/parse_pdf.py \
  /tmp/buct-p1-01-tests/synthetic-two-column.pdf \
  /tmp/buct-p1-01-tests/release-parsed --ocr never --render-pages first
python3 submission/scripts/parse_pdf.py \
  /tmp/buct-p1-01-tests/synthetic-two-column.pdf \
  /tmp/buct-p1-01-tests/release-parsed-repeat --ocr never --render-pages first
```

内联Python断言结果：**PASS**。两次 `document.json/document.md/blocks.jsonl/tables.json/manifest.json` 的 SHA-256 分别一致。

正常结果：2页、37行、33正文行、22块、4条运行页眉页脚、2个首页front-matter候选、1个表格候选（3行）、1个公式候选、2条参考文献；无空文字页。确认：

- 较窄居中副标题排在左右栏之前；左栏 `2 Methods` 排在右栏首段之前，不串栏。
- 公式编号被Poppler拆到相邻行后仍合并为同一个raw-text公式候选，`formula_number=1`，`latex=null`。
- 每条编号参考文献独立成块；表格cell有row/column且合并状态保持unresolved。
- 所有正文行均有四维bbox与稳定阅读ID；首页PNG存在。用图像读取工具实际查看了 `/tmp/buct-p1-01-tests/final-parsed/previews/page-0001.png`，版面与夹具设计一致。

过程中真实发现并修复了：非法数学Unicode字符范围、编号参考文献被合并、公式编号拆行未识别、居中副标题被分到右栏、示例bbox不符。最终回归均通过。

## 2. 错误退出与部分完成

实际调用形式：

```bash
python3 submission/scripts/parse_pdf.py INPUT OUTPUT --ocr never  # corrupt/missing/encrypted
python3 submission/scripts/parse_pdf.py synthetic-blank.pdf blank-out --ocr auto
```

捕获真实退出码并读取JSON：**PASS**。

| 路径 | 实际结果 |
|---|---|
| 损坏PDF | exit 4；`failure.json.status=failed` |
| 不存在输入 | exit 2 |
| 加密PDF | exit 4；`failure.json.status=failed` |
| 有效但无文字层，且Tesseract缺失 | exit 0；`document.json.status=partial`，empty_pages=1，包含 `ocr_unavailable`，未声称识别成功 |

`run_case.py` 的无PDF目录测试返回 exit 1，仍保留原case_id、完整contract和 `status=partial` 的 `result.json`，documents为空。

## 3. Runtime契约、可编辑结果与证据校验

执行了：

```bash
python3 submission/scripts/run_case.py \
  --input-dir /tmp/buct-p1-01-tests/case-input \
  --work-dir /tmp/buct-p1-01-tests/final-work \
  --output-dir /tmp/buct-p1-01-tests/final-output --ocr never
python3 submission/scripts/finalize_result.py \
  /tmp/buct-p1-01-tests/final-output/result.json \
  /tmp/buct-p1-01-tests/final-task-result.json
```

**PASS**：动态读到 `case_id=synthetic-case-001` 和直接contract键 `answer/evidence/custom_required_field`；完整原对象及自定义顶层字段保留；输出含sources哈希、documents、status、uncertainty、5条顺序change记录以及复制的 editable Markdown/JSON。

另分别提交坏消息：

- 非逐字 `quote="fabricated wording"`：exit 2；result哈希不变。
- `[0,0,1,1]` 的锚外bbox：exit 2；result哈希不变。
- 真实line_id、page、逐字quote与锚内bbox：exit 0；最终答案、evidence和change records写入。

## 4. 交付内最小 SYNTHETIC 示例

最终执行：

```bash
python3 submission/examples/synthetic/make_input.py /tmp/buct-p1-01-release-example-input
python3 submission/scripts/run_case.py \
  --input-dir /tmp/buct-p1-01-release-example-input \
  --work-dir /tmp/buct-p1-01-release-example-work \
  --output-dir /tmp/buct-p1-01-release-example-output --ocr never
python3 submission/scripts/finalize_result.py \
  /tmp/buct-p1-01-release-example-output/result.json \
  /tmp/buct-p1-01-release-example-work/task_result.json \
  --status success --reason "SYNTHETIC release example"
```

**PASS**：生成PDF、发现case、解析、真实行锚/bbox核验、最终结果均成功。示例在包内多处明确标记 SYNTHETIC/example_only，不冒充官方结果。

## 5. 官方checker与严格平台约束

子智能体阶段使用默认目录名 `submission` 校验；主线复审将 Skill 名称改为 `evidence-anchored-pdf-parsing`，并按检查器支持的显式名称参数复验：

```bash
python3 /tmp/brain-skills/skill-creator/scripts/check_skill.py \
  /bohr-workspace/user-files/项目/bohrium/buct-p1/01-document-parsing/submission \
  --name evidence-anchored-pdf-parsing
```

主线复审输出：`OK: 14 files, 76139 bytes`。

主线复审递归读取所有文件：14个UTF-8文本文件，总76139字节；单文件均低于500KB，总量低于2MB；无symlink、NUL、`__pycache__`/pyc、作者沙盒绝对路径、常见私钥/token模式。frontmatter按顺序只有 `name` 和 `description`；`GITHUB_URL.txt` 第一行为要求的 `PENDING_USER_PUBLIC_GITHUB_URL`。

已读回 `SKILL.md`、`USAGE.md`、`GITHUB_URL.txt`、`finalize_result.py` 和 synthetic task-result；脚本最终语法编译及checker在最后一次代码修改后重新执行通过。

## 覆盖与未覆盖

已覆盖synthetic双栏顺序、居中跨栏span、章节、front-matter候选、页眉页脚、表格候选、拆行公式编号、参考文献、所有行/块证据、首图预览、重复确定性、无文字层降级、损坏/缺失/加密、无PDF、contract保留、非法证据拒绝、最小端到端示例与文件约束。

**未覆盖/不得声称：**

1. 未获得或运行组织方固定三个科研案例；未运行官方DeepSeek Harness中的完整Agent；未测三重复或正式评分。
2. 未做基础Agent与Skill Agent对照，未证明质量/效率增益，未声称任何benchmark分数。
3. 当前无Tesseract，未测扫描件成功OCR、OCR语言包、旋转扫描、图片表格或中文OCR；只测了降级。
4. 未验证三栏以上、旋转/重叠层、异常字体乱码、复杂边注、跨页续表、真实合并单元格/多层表头、完整公式LaTeX/MathML或科学图像理解。
5. 未单独测试standalone `output_contract.json` 优先级、Poppler缺失、子进程真实超时；这些路径有实现和退出规则，但不能写成已实测。
6. 测试夹具是规则构造的小型文本PDF，不代表真实科研论文的总体准确率或泛化性能。
