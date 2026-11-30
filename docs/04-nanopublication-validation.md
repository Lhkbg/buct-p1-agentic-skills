# 实测验证记录

验证日期：2026-11-30。`ROOT`均指本题 `04-nanopublication` 目录。所有运行时case、脚本生成输出、安装依赖和故障注入只在 `/tmp`；测试结束后由测试器清理各自临时目录。原始最终输出保存在同目录 `check-skill.txt`、`test-results.txt`、`test-results-rdflib.txt`、`rdflib-results.txt`、`resource-audit.txt`。

## 0. 验证范围与实际输入状态

实际检查命令：

```bash
for p in /input/case.json /input/task.md; do
  if [ -e "$p" ]; then echo "PRESENT $p"; else echo "ABSENT $p"; fi
done
```

实际输出：

```text
ABSENT /input/case.json
ABSENT /input/task.md
```

因此只用submission中明确标注SYNTHETIC的同接口输入和/tmp测试目录。未运行组织方三个固定案例、官方DeepSeek Harness、白板、真实科研论文/PDF视觉/OCR、基础Agent对照或三次重复实验。本页全部是本地脚本测试，不是官方测试结果、官方分数或质量/效率增益证明。

## 1. `check_skill.py`与资源审计

最终实际执行：

```bash
python3 /tmp/brain-skills/skill-creator/scripts/check_skill.py \
  submission --name atomic-evidence-nanopublication
```

真实输出，退出码0：

```text
OK: 13 files, 136921 bytes
```

这只是所提供的本地资源checker，不是组织方固定案例测评。另实际执行Python资源审计（源码/JSON/文档逐文件UTF-8解码、Python AST、symlink/cache/VCS/常见私钥和个人绝对路径模式、frontmatter、样例计数、大小和SHA-256），退出码0。最终汇总：

```text
SUMMARY files 13 bytes 136921 max_file_bytes 42528 submission_tree_sha256 588d07423fde7c66dff992ad83ca6389a18950ee4ff5d00ea9f1ffae67c93b0d
SUMMARY frontmatter_keys ['name', 'description'] github_first_line PENDING_USER_PUBLIC_GITHUB_URL
SUMMARY synthetic_assertions 24 support_counts {'direct': 20, 'indirect_inference': 2, 'unsupported': 2}
PASS UTF-8, AST, <=50 files, <=2MiB total, <=500KiB each, no symlink/cache/VCS/private-key-pattern/personal-absolute-path
```

逐文件大小与SHA-256见 `resource-audit.txt`。审计覆盖整个04输出树的symlink/cache，并单独审计submission的UTF-8和大小；满足≤50文件、≤2MiB、单文件≤500KiB。

## 2. 最终正常/故障测试：无可选RDF依赖路径

实际命令：

```bash
set -o pipefail
export PYTHONDONTWRITEBYTECODE=1
unset PYTHONPATH
TIMEFORMAT='ELAPSED=%R s'
time python review/tests/test_nanopub_workflow.py 2>&1 \
  | tee review/test-results.txt
```

真实结果：**Ran 25 tests in 53.855s，OK；总命令exit 0；shell计时54.022s**。

```text
Ran 25 tests in 53.855s
OK
ELAPSED=54.022 s
```

25项均实际运行并通过，包括：

| 测试 | 实际验证/故障检出 |
|---|---|
| 01–02 | 24条完整样例正常init/finalize/check-result；20 direct、2 indirect、2 unsupported；case、合同9字段、1实际source、2 uncertainties；所有quote与真实锚点字符切片相等；未报告作者/标识符不补全 |
| 03 | JSON-LD恰有head/assertion/provenance/pubinfo四角色；实际subject→predicate→object方向正确；无伪造DOI或Trusty URI |
| 04 | 相同draft重复finalize，所有输出文件逐字节一致 |
| 05–10 | 无证据、未知source、未知anchor、错短引、越界偏移、错页段分别检出 `MISSING_EVIDENCE`、`UNKNOWN_SOURCE`、`UNKNOWN_ANCHOR`、`INVALID_QUOTE`、`INVALID_QUOTE_RANGE`、`LOCATOR_MISMATCH`；失败状态partial，未通过断言 withheld from RDF |
| 11–13 | unsupported偷加证据、间接推论缺理由、unsupported缺uncertainty分别检出 |
| 14 | 原合同值缺失检出 `MISSING_CONTRACT_FIELD`；恢复后手工删除result合同key，独立guard检出 `RESULT_MISMATCH` |
| 15 | init后修改实际材料，检出 `SOURCE_HASH_MISMATCH` |
| 16–17 | 篡改JSON-LD图ID、向TTL追加非法语法，guard分别检出 `JSONLD_DATASET_MISMATCH` 与 `INVALID_TURTLE` |
| 18 | `python -S`且移除PYTHONPATH时正常finalize；schema和RDF都实际走builtin fallback |
| 19–20 | 坏JSON和错误根类型exit 2；初始化立即给partial及可解析空JSON-LD；重复init拒绝覆盖并exit 2 |
| 21–23 |因果flag和重复span可检出；未知uncertainty引用可检出；删除result sources并篡改status后guard拒绝 |
| 24 | 先成功、再将唯一断言改成无证据重导出，旧TTL全部删除，JSON-LD为 `[]`，并检出MISSING_EVIDENCE；不保留陈旧成功RDF |
| 25 | Agent文本/metadata ingest实际成功：状态agent_extracted_text、24锚点，随后finalize exit 0 |

预期失败测试断言CLI exit 1/2及具体finding；总测试OK不表示错误样例被接受。

## 3. 最终同一测试套件：启用临时RDFLib

依赖仅按实际执行安装到临时目录：

```bash
python -m pip install --disable-pip-version-check --no-input \
  --target /tmp/nanopub-rdflib 'rdflib>=7,<8'
```

实际安装 `rdflib 7.6.0` 与 `pyparsing 3.3.3`，没有把包复制到submission。随后实际运行：

```bash
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH=/tmp/nanopub-rdflib
TIMEFORMAT='ELAPSED=%R s'
time python review/tests/test_nanopub_workflow.py 2>&1 \
  | tee review/test-results-rdflib.txt
```

真实结果：**Ran 25 tests in 55.367s，OK；总命令exit 0；shell计时55.516s**。同一测试18在子进程移除PYTHONPATH，所以仍实际验证依赖缺失降级，其余用例实际启用RDFLib 7.6.0。

## 4. 完整24条样例的第三方解析实测

实际使用同版本工作稿和临时RDFLib执行完整导出与guard：

```bash
PYTHONPATH=/tmp/nanopub-rdflib python submission/scripts/nanopub.py finalize \
  --work "$RUN/work" --output "$RUN/output"
PYTHONPATH=/tmp/nanopub-rdflib python submission/scripts/nanopub.py check-result \
  --work "$RUN/work" --output "$RUN/output"
```

两步最终真实输出均为0 errors/0 warnings，quad数1209。随后独立RDFLib脚本逐个解析JSON-LD与全部TTL，实际输出：

```text
finalize pass: 0 errors, 0 warnings; RDF quads=1209
check-result pass: 0 errors, 0 warnings
status success case_id synthetic-nanopub-001 assertions 24 sources 1 uncertainty 2
rdflib_version 7.6.0 jsonld_quads 1209 turtle_files 96 turtle_quads 1209 expected_quads 1209 result_artifacts 100
```

这是显式SYNTHETIC语料的结构和解析测试，不是科学事实核验。100个清单文件由96份TTL加result.json、assertions.jsonl、nanopublications.jsonld、rdf-manifest.json组成。

### 实测中发现并修复的问题（未将中间失败写成通过）

1. 最初RDFLib互操作实际失败：生成调用列表1223、JSON-LD合并唯一三元组1062、TTL图集合1209。进一步命令确认有14个同图重复，JSON-LD `quads()`也是1209。修复为先按唯一四元组去重，再按命名图quads比较；最终才有以上1209=1209=1209。
2. 初版测试器根目录少一级，23项均在实际功能前报FileNotFoundError（0.046s，exit 1）；修复路径后重跑。另两个测试编排问题（重复init覆盖checkpoint、fallback子进程继承临时PYTHONPATH）也按实际错误修正，最终记录只对应完整重跑的25项。
3. 代码审查后加入并实测：空导出清理旧TTL、Agent ingest回写路径序列化、来源版本用 `dcterms:hasVersion` 字面量而非实体语义的 `prov:hadRevision`。对应回归均已通过。

## 5. 结果可复核路径与真实边界

- 测试实现：`review/tests/test_nanopub_workflow.py`。
- 最终原始输出：`review/test-results.txt`、`review/test-results-rdflib.txt`、`review/rdflib-results.txt`。
- checker和审计：`review/check-skill.txt`、`review/resource-audit.txt`。
- 参考项目、许可证、commit获取限制与实际采用：`review/github-research.md`。

当前未验证真实PDF视觉一致性、扫描OCR、复杂期刊双栏、图中公式或长篇材料；没有同论文/同预算基础Agent对照，不能声称正确率、效率增益、官方分数或排名。内置解析只覆盖本导出的JSON-LD/Turtle子集；技术校验不能穷举语义最小充分性、主体混淆或所有关系方向错误。

用户未提供公开作品URL，且本任务禁止创建/提交公开仓库，因此 `GITHUB_URL.txt` 第一行保持 `PENDING_USER_PUBLIC_GITHUB_URL`，没有执行发布、未登录公开访问验证或附加分声明。GitHub参考项目的commit同样因实际访问失败标为未获得，未伪造SHA。
