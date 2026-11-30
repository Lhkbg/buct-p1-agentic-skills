# `methods_plan.json` 数据约定

计划是事实与正文的中间层，不是预写答案。所有 ID 在同一类别内唯一；建议用 `P-`、`S-`、`SET-`、`D-`、`E-`、`B-`、`R-`、`L-`、`G-` 前缀。

## 通用证据与事实

```json
{
  "source_path": "materials/config.yaml",
  "locator": "line=3",
  "excerpt": "learning_rate: 0.001"
}
```

PDF 另加 `text_path: "extracted/materials/paper.pdf.txt"`。事实对象写 `{ "value": ..., "evidence": [...] }`；`0` 和 `false` 是有效值，空字符串不是。`source_path` 必须来自 `inspection.json.materials`，摘录空白归一化后逐字存在且落在声明行/页内。

## 顶层字段

- `case_id`：与输入一致。
- `parameters[]`：`id,name,value,unit,object,phase,evidence`。`phase` 为 `training/validation/testing/shared/preprocessing`；`unit` 键必须存在，无单位用 `null`。参数本身即事实对象。
- `steps[]`：`id,order,input,operation,output,decision,evidence`。`order` 为唯一正整数；`decision` 可为“无分支，检查输出存在”，但该说法仍需材料支持。
- `settings[]`：每条 `id,phase`，以及事实对象 `hardware,software_versions,seed,repeats`。三个阶段各一条；种子可为列表，列表长度须等于重复次数。
- `datasets[]`：`id,name,evidence,version,size,preprocessing_step_ids,splits`。`version/size` 是事实对象；`preprocessing_step_ids` 指向已定义步骤。每个 split 为 `subset,count,proportion,random_method,seed,purpose`，其中前四个为事实对象，三类子集各一条。
- `evaluation[]`：`id,phase,metrics`。每个 metric 为 `name,statistic,repeats,seed_set`，后三项为事实对象；重复/种子须与同阶段设置一致。
- `baselines[]`：`id,name,evidence,version,same_budget,budget,metrics`。`same_budget.value=true` 才通过同预算检查；`false` 或 `"unknown"` 均需追问并限制比较结论。指标在测试阶段与 `evaluation` 对齐。
- `reproducibility`：事实对象 `code_version,environment,data_access`，以及 `commands[]`。命令记录为 `id,phase,working_directory,command`，其中 `command` 是事实对象；三个阶段各至少一条。
- `limitations[]`：`id,scenario,expected_failure,scope,evidence`。`scenario` 应描述具体输入/环境，`expected_failure` 写后果，`scope` 写适用边界。
- `gaps[]`：`id,kind,target,question,reason,status,observed_values,evidence`。`kind=missing/conflict/uncertain`；开放项 `status=open`。冲突至少记录两个 `observed_values` 及各自证据。`target` 使用 QA 报告中的字段路径，或冲突参数键 `parameter:名称:阶段`。

## 正文锚点

每个对应块只放一个同类锚点，并在全稿唯一：

```markdown
训练采用 learning_rate=0.001。 <!-- param:P-LR -->
读取训练配置并解析数据。 <!-- step:S-LOAD -->
硬件为 NVIDIA A100 80GB；软件为 Python 3.11.8、PyTorch 2.2.1；种子为 11, 22, 33；重复 3 次。 <!-- setting:SET-TRAIN -->
数据使用 SynthTab v1。 <!-- dataset:D-MAIN -->
测试以宏平均 F1 的均值和标准差统计。 <!-- evaluation:E-TEST -->
基线为 SynthBase 1.4。 <!-- baseline:B-MAIN -->
在仓库根目录执行 `python train.py --config config.yaml`。 <!-- command:R-TRAIN -->
当字段缺失率超过材料记录范围时，预处理会停止。 <!-- limitation:L-MISSING -->
[待作者确认：配置与日志学习率冲突] <!-- gap:G-LR -->
```

参数和设置的值、步骤操作、命令等须与计划文本一致。带阶段的锚点必须位于相应“训练/验证/测试”标题下；基线锚点位于基线/对照节即可。表格与段落均可，但不能仅靠 HTML 注释而没有可读正文。
