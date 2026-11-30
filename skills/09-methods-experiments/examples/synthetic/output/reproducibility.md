# 可复现性清单

| 项目 | 已记录内容 | 来源定位 |
|---|---|---|
| 代码版本 | syn0001 | materials/config.yaml#line=2 |
| 环境/依赖 | Python 3.11.8; PyTorch 2.2.1; Ubuntu 22.04 | materials/environment.txt#line=1-2 |
| 数据获取 | local path materials/synthtab.csv recorded by the author; raw data are not bundled in this synthetic interface example | materials/dataset.md#line=2 |

## 命令

| 命令 ID | 阶段 | 工作目录 | 命令 | 来源定位 |
|---|---|---|---|---|
| R-TRAIN | training | repository root | python train.py --config materials/config.yaml | materials/config.yaml#line=9 |
| R-VALIDATION | validation | repository root | python evaluate.py --split validation --config materials/config.yaml | materials/config.yaml#line=10 |
| R-TEST | testing | repository root | python evaluate.py --split test --config materials/config.yaml | materials/config.yaml#line=11 |

命令仅在实际来源明确给出时列为已验证文本；是否能在当前机器成功执行需另行实测。
