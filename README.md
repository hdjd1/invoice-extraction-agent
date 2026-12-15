# 开票智能体 · LLM 抽取 × 校验闸门 × RPA 执行（脱敏复刻版）

> 一条自动化链路：**非结构化报文 → 结构化开票要素 → 缺失字段拦截 → 人工确认 → Excel 交接 → RPA 开票**
>
> 原始智能体基于 Coze 工作流搭建；本仓库用 Python 复现其中**校验与闸门**这一层的思路，便于直接运行、阅读与测试。
> 全部样本为人工合成的假数据，**不含任何公司代码、客户信息或发票记录**。

## 为什么做这个

开票场景里，原始信息以非结构化报文形式存在，原流程依赖人工摘取**发票抬头、税号、金额、费率、项目名称**后再手工录入开票系统：重复、慢，且填错字段的返工成本高。

大模型能完成抽取，但输出不稳定——字段可能漏、格式可能错、也可能被“猜”出来。这个项目的重点不在于“接一个大模型”，而在于**用确定性校验把模型的不确定性挡在开票动作之前**。

## 链路总览

```mermaid
flowchart LR
    A[原始报文] --> B{按开票主体路由}
    B --> C1[主体 A 抽取链路<br/>DeepSeek-V4.1-Flash]
    B --> C2[主体 B 抽取链路<br/>GLM-4.2]
    C1 --> D[结构化开票要素 JSON]
    C2 --> D
    D --> E{缺失 / 非法字段?}
    E -- 是 --> F[中断开票<br/>生成补录回问话术]
    E -- 否 --> G[交互表单人工确认]
    G -- 取消 --> I[终止]
    G -- 开票 --> H[写入 Excel]
    H --> J[RPA 读取并执行开票]
```

## 四个关键设计

| 设计 | 说明 |
|---|---|
| **双主体路由** | 不同开票主体的字段口径与项目名称模板不同，按主体分流到两条抽取链路（DeepSeek-V4.1-Flash / GLM-4.2），避免跨主体字段错配 |
| **占位符缺失拦截** | 模型对无法确定的字段输出 `__MISSING__`；校验层把 `None` / 空串 / 占位符一律判为缺失，中断流程并列出“请补充：发票抬头……”回问话术。**是否放行由校验层判定，不信任模型自报完整** |
| **人工确认闸门** | 字段校验通过 ≠ 允许开票。必须由人工在交互表单中确认后，才允许写入 Excel 并触发下游 RPA |
| **Excel 交接** | 以 Excel 作为智能体与 RPA 的交接介质，既有 RPA 开票流程零改造复用，同时保留可审计的中间记录 |

更多说明见 [`docs/architecture.md`](docs/architecture.md)。

## 仓库结构

```
invoice-extraction-agent/
├─ demo.py                              # 跑一遍合成样本，查看校验与闸门结果
├─ src/validator.py                     # 校验层：缺失检测 / 数值校验 / 回问话术 / 开票闸门
├─ tests/test_validator.py              # 单元测试（标准库 unittest）
├─ data/samples/synthetic_invoices.json # 6 条合成样本（正常、占位符、空值、非法数值、多字段缺失、未确认）
├─ prompts/invoice_extract.md           # 结构化抽取提示词模板（脱敏）
├─ config/subjects.example.json         # 按主体路由的示例配置（模型 + 项目名称模板）
└─ docs/
   ├─ architecture.md                   # 链路与设计说明
   └─ evaluation.md                     # 评测方法与指标口径（不含线上数据）
```

## 本地运行

无第三方依赖，Python 3.9+ 即可：

```bash
# 1. 跑演示：查看 6 条合成样本的校验与闸门输出
python demo.py

# 2. 跑测试
python -m unittest discover -s tests -t . -v
```

演示输出示例（节选）：

```
[S-001] validation_ok=True gate_allowed=True stage=ready_to_hand_off
    reason: 校验通过且已人工确认，可写入 Excel 交付下游 RPA 执行。

[S-002] validation_ok=False gate_allowed=False stage=validation_blocked
    follow_up: 请补充：发票抬头。

[S-006] validation_ok=True gate_allowed=False stage=awaiting_human_confirmation
    reason: 字段校验通过，等待人工在交互表单中确认后才允许写入 Excel 并触发开票。
```

## 评测

公开仓库不包含真实业务数据与线上指标；评测方法（字段级准确率、缺失拦截召回、误拦率、回问有效性等）见 [`docs/evaluation.md`](docs/evaluation.md)。当前仓库内的测试只验证校验与闸门逻辑本身。

## 边界声明 / Disclaimer

- 本仓库为**脱敏复刻版**：不包含任何公司的真实字段口径明细、客户名称、发票记录或内部系统截图；
- 原始 **Coze 工作流、交互表单与 RPA 工程文件属于原公司资产**，不在本仓库内；
- `data/samples/` 中的抬头、税号、金额、项目名称全部为虚构示例；
- 模型名称（DeepSeek-V4.1-Flash、GLM-4.2）仅用于说明路由设计，仓库不包含模型调用代码与密钥。

## License

MIT，见 [LICENSE](LICENSE)。
