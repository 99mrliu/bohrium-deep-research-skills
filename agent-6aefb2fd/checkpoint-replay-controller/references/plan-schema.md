# Plan schema 与命令接口

本文是 `scripts/checkpoint_runner.py` 的接口约束。JSON 必须是 UTF-8；不接受 JSONC 注释。

## 顶层

| 键 | 类型 | 必需 | 含义 |
|---|---|---|---|
| `stages` | 非空对象数组 | 是 | 文件产生型阶段及其依赖 |
| `contract` | 对象 | 是 | 当前 `case.json/output_contract` 每个键到最终文件或结构化值的映射 |
| `synthetic` | 布尔 | 否 | 合成演示标记；正式案例不得借此伪造内容 |

`case.json` 必须包含 `case_id` 和非空 `output_contract`。契约可以是直接字段映射、`{"fields": [{"name": ...}]}`、`{"fields": {...}}`、字段数组或 JSON-Schema 风格 `properties`／`required`；控制器提取实际字段名，不把 `fields` 误当作产物字段。`plan.contract` 键集合必须与提取后的字段名完全一致。`case_id`、`status`、`sources`、`uncertainty`、`change_records`、`exceptions`、`controller`、`synthetic` 是结果保留字段，不能同时作为契约字段。

## 阶段对象

| 键 | 类型 | 必需 | 约束 |
|---|---|---|---|
| `name` | 字符串 | 是 | 唯一；仅字母、数字、`.`、`_`、`-` |
| `argv` | 非空字符串数组 | 是 | 直接传给 `subprocess.Popen`，固定 `shell=False`；不解析管道、重定向或 shell 变量 |
| `inputs` | 字符串数组 | 是 | 所有代码和输入逐文件声明；每项必须是存在的普通文件，不能是目录或符号链接 |
| `outputs` | 非空字符串数组 | 是 | 每项是普通文件目标；必须位于 work/output，且跨阶段不能重复声明 |
| `timeout_seconds` | 正数 | 是 | 单阶段超时；实际还受本次剩余总预算约束 |
| `depends_on` | 字符串数组 | 否 | 默认 `[]`；只能引用已定义阶段，不得重复、自依赖或成环 |

执行顺序由依赖拓扑决定，同层顺序保持 plan 中的相对顺序。不要依赖 shell 的当前目录；阶段进程 cwd 固定为 work，建议所有参数使用绝对占位路径。

### 为什么代码也必须放入 inputs

指纹不会对 `argv` 中“看起来像 Python 文件”的参数做猜测。只有列入 `inputs` 的代码、规则表、查询模板和数据才逐文件 SHA256。漏列代码会使代码修改无法被控制器发现。

## 占位符和路径

- `{plan_dir}`：plan JSON 的父目录。
- `{input}`：`--input` 的根目录，正式默认 `/input`。
- `{work}`：`--work` 解析后的目录。
- `{output}`：`--output` 解析后的目录。

`argv` 中直接替换占位文本；其他参数原样传递。`inputs`／`outputs` 展开后若为相对路径，以 `plan_dir` 为基准。所有路径使用 `resolve()` 后再做包含检查。

阶段输出若逃逸 work/output、占用控制器状态／ledger／result、位于失败现场目录或与其他阶段重复，会在启动时以退出码 3 拒绝。契约路径若逃逸 output 同样拒绝。此检查针对**声明路径**；它不是对不可信进程的操作系统沙箱。

## contract 映射

以下两种文件写法等价：

```json
{"path": "statistics.json"}
```

```json
{"path": "{output}/statistics.json"}
```

也可直接用字符串 `"statistics.json"` 作为简写。契约文件必须同时出现在某一阶段的 `outputs` 中，不能用未被工作流产出的无关旧文件封口。成功后 result 字段值为相对 output 的 POSIX 风格路径。

结构化值写法：

```json
{"value": {"method": "descriptive", "multiple_testing": false, "maximum_n": 0}}
```

一个 `contract` 项必须且只能含 `path` 或 `value` 之一。成功封口会递归拒绝 `null`、空白字符串、空数组和空对象，包括嵌套空叶子。`0` 和 `false` 不被误判为空。文件必须实际存在且为普通文件；控制器不用空文件补契约。

## CLI

```text
checkpoint_runner.py --case CASE --plan PLAN --work WORK --output OUTPUT
                     [--input /input] [--mode run|verify|finalize]
                     [--budget-seconds 900]
```

- `run`：启动即写 partial result；执行或跳过阶段；最终复审并封口。
- `verify`：不启动阶段，不改 result；复审 checkpoint、当前代码／输入、全部声明输出、契约以及现有 result 的字段与状态。
- `finalize`：不启动阶段；将本次审计写入 ledger，并重写 result。它不能恢复失败阶段。

`--work` 与 `--output` 必须不同。`--input` 主要为可移植合成副本提供，正式案例保持默认 `/input`。

## 退出码

| 码 | 含义 |
|---:|---|
| 0 | run/finalize 完整封口，或 verify 通过 |
| 2 | 阶段失败／阻断、输出缺失或变化、契约空值、审计不通过；result 保持 partial |
| 3 | 参数、JSON、schema、路径、损坏状态或控制器错误；不能解释为分析成功 |

stdout 的最终摘要和 stderr 的配置错误均为 JSON。阶段自身 stdout/stderr 在失败时完整保存到失败现场，不混入控制器 JSON 摘要。

## 控制器运行文件

| 文件 | 作用 |
|---|---|
| `work/checkpoint_state.json` | 每阶段当前状态、指纹、输入和输出哈希、attempt、完成时间 |
| `output/run_ledger.json` | 跨多次 run/finalize 的机器可读事件与阶段结果 |
| `output/result.json` | 原始 case_id、完整契约字段、状态、来源、异常和变更记录 |
| `work/failures/<stage>/attempt_NNNN/` | `failure.json`、`stdout.txt`、`stderr.txt` 与未清理的部分产物定位 |
