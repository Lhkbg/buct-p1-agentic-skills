# 运行合同

- 官方安装位置：`/skills/weekly-skill`；输入：`/input/case.json`、`/input/task.md` 与案例实际材料。
- 中间文件：`/app/work`；最终可编辑产物：`/app/output`。本地合成测试可用命令行参数改到 `/tmp`。
- 仅依赖 Python 3 标准库；PDF 文本提取优先使用运行环境已有的 `pdftotext`，不可用时调用平台 PDF 工具。不要联网安装依赖。
- 在任何网络、模型或 PDF 服务失败时，保存已有可编辑部分，记录 `partial` 或 `failed`，不声称服务已执行。
- `result.json` 顶层先继承合同字段，再写运行字段；原合同完整保存在 `output_contract` 快照。保留 `case_id`、`status`、`artifacts`、`sources`、`uncertainty`、`change_records`、`qa` 和 `counts`。
- `sources` 来自发现的实际文件，含 SHA-256；PDF 同时列原文件和提取文本。`change_records` 记录输入/草稿哈希、产物写入及独立 QA。
- 资源包最多 50 个 UTF-8 文本文件、总计 2MB、单文件 500KB；无符号链接、缓存、密钥、个人绝对路径。`GITHUB_URL.txt` 保持 `PENDING_USER_PUBLIC_GITHUB_URL`，除非用户之后提供真实公开仓库地址。
- 合成样例不是正式案例、白板或官方测试；`synthetic=true` 且 `qa.official_test=false`。正式输入到来时，不复用合成计划或正文。
