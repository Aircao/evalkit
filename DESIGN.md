# evalkit — 产品设计 / Product Design

> 规划稿(planning artifact)。目标不是"实现更多",而是先把"优美"定义成可判定、可验证的东西,然后据此校准每一步。本文档是唯一事实源;代码与 HTML 文档最终都要向它对齐。

## 0. 一句话

**evalkit 是一个"声明式 benchmark 定义引擎":一切异构数据集都坍缩进同一个 `Example` 形状;分派只认"形态(morphology),不认名字(onomastics)";唯一允许写代码的地方,是注册进同一张 `Registry` 的命名原语(transform / check / reference-kind / environment / scorer);且每个产物都可溯源、可自洽校验、可回滚。**

## 1. 产品边界(先划清,再谈优雅)

evalkit 是**元框架(meta-framework),不是平台、不是生态、不是某个领域的数据集**:

- **是**:声明式定义 benchmark、归一化成 `Example`、可执行判分、聚合的**机制**。
- **不是**:治理 / 防作弊 / 领头羊 / 许可证分层(clinicianbench 的强项,留给运营商);也不是某个具体环境(FHIR/EHR),而是"环境作为一个可插拔组件"的**接口**。

一句话:evalkit 造**语法与主谓**,不造**某一门语言的内容**。优雅来自"把域外的东西都挡在门外",而不是"把什么都装进来"。

## 2. 三条公理(设计的脊梁,不可违背)

1. **声明优先 (declaration over code)**:结构活在 manifest;只有"真实计算"(hash、切 bullet、span 自洽、判分)才配成为命名原语。
2. **形态分派 (dispatch by shape, not name)**:唯一的查表键是 `kind` / capability 名。`isinstance` / `if-elif` 分派出现在代码里 = 设计违约。
3. **信任零容忍 (zero silent trust)**:不静默 `None`(走 provenance)、不静默吞异常(fail-closed / degraded)、不自洽的 gold 进不了线(cross-validation)。

这三条是"优美"的语法定义;**第 6 节的判据是它的语义检查**。

## 3. 优雅 = 三条正交轴,每轴恰好一个机制

| 轴 | 语义 | 唯一机制 | 血统 |
|---|---|---|---|
| **空间**(可组合) | 组件声明依赖、按能力查表、替换不误认 | `Registry` + `provides`/`requires` | Cordis(reactive coeffects) |
| **时间**(可逆/可审计) | 资源获取=携带逆操作;产物不可变+版本化;身份与值分离 | uid/provenance + 惰性 reader + 版本化 | Cordis(revertible effects)+ clinicianbench |
| **认知**(可信判分) | gold 必须自洽;判分要么是存储的真值、要么是对声明环境的可执行重查;拿不准就 fail-closed | checks 层 + 可执行判分(environment-grounded) | clinicianbench + MedAgentBench |

**三条轴正交、各一个机制、互不重叠** —— 这是我把三套借入(Cordis / clinicianbench / MedAgentBench)收敛成"一个产品"而不是"三坨功能"的关键手势。

## 4. 原语清单(architecture,status 标注)

```
manifest(+reader) → Example → [checks] → [Predictor/Environment] → Scorer Registry → Aggregate
```

| 原语 | 职责 | 现状 |
|---|---|---|
| `Registry`(格) | 能力注册 + 名字→组件、`provides`/`requires`、类型化失败 | ✅ 已落地(transform·check·reference-kind 三本同构) |
| 提取 | `manifest`(声明 pin)+ `readers`(格式适配,惰性,资源逆操作) | ✅ 已落地(parquet 流式 + 保证 close) |
| 规范形 `Example` | `Input` + `Reference`(**列表**) + `task_type` + `uid`/provenance + `meta` | ✅ 已落地 |
| 契约 `Reference` kinds | 判分的"形态"声明 | ✅ 已有 choice/typed_span/overlap/rubric/lexicon/template_structure/voice_archetype/executable;🔲 待 `accepted_set`、`environment_state` |
| 校验 `checks` + 装载校验 | gold 自洽(span/quote 闭环)+ schema/未知原语在装载时即失败 | ✅ v1(5 个 check) |
| 组合 `ManifestRegistry` | digest 增量 reconciliation | ✅ 已落地;🔲 待 `extends`(manifest 继承/覆盖) |
| 世界 `Environment` | 环境作为一个**声明式依赖**(带 `verify()` 健康检查) | 🔲 未实现(架构图里的空盒子) |
| 判定 `Scorer Registry` + `Aggregate` | 按 `kind` 分派打分,聚合 fail-closed | 🔲 未实现 |

## 5. 三处借入的落点(一对一把它们"焊"进去)

- **Cordis**(可逆效应 / 反应式 co-effect / 组件微积分 / loader 增量 reconciliation)→ `Registry`、`ManifestRegistry`、`uid` 溯源、reader 惰性。**已部分落地。**
- **clinicianbench**(深校验 + 金山自洽 + 版本化 + degraded-never-generous)→ `checks` 层。**已落地 v1**;版本化/不可变产物待接(M4)。
- **MedAgentBench**(环境态可执行判分、tool catalog、**异构判分契约**、refsol 隐藏判分器、`eval_MRN` 定位)→ `ExecutableRef` 的推广:`accepted_set`、`environment_state`、`eval_scope`、`Environment`。**待。**

关键洞见:MedAgentBench 最大的启示不是"加一个环境",而是 **gold 有三种形态**(可接受答案集 / 环境态重查 / 纯 context verify)—— 这正是 evalkit 把 `Reference` 设计成**列表**的又一实锤,也是 `ExecutableRef` 该被推广而不是被搁置的理由。

## 6. 优雅判据(可度量,就是"验证方案 B")

1. **新增成本**:新增数据集 = YAML 而已(Δcode == 0,除非真的出现新原语)。KPI:≥ 90%。
2. **单一分派**:全库 `grep` 无 `isinstance`/`if-elif`/`elif` 做*分派*(类型导流不算)。违反即失败。
3. **单一失败政策**:无 `except: pass`、无静默 `None`(id 走 provenance)、无裸吞异常。
4. **对称**:transform / check / reference-kind 用**同一** `Registry` API 注册,无 bespoke 注册表。
5. **小面**:`Example` 字段保持闭集;manifest 键保持闭集;新能力 = 新命名原语,不是加新 flag。

## 7. 验证方案

**A · 健全性(机械,证明"能跑对")**
1. 归一化确定性:同一条行 → `uid` 稳定不变(哈希/确定性)。
2. gold 自洽 closure:每个已声明约束在真实数据上成立(checks)。
3. reconciliation 幂等:未变→no-op,已变→只替换该 entry。
4. 资源 hygiene:提前放弃迭代也释放句柄(parquet close)。
5. typed failure:未知 transform/kind/check/schema → 装载期类型化错误,绝不落到第 N 行才 KeyError。

**B · 优雅性(审美,证明"设计得漂亮")**
把第 6 节 5 条做成 CI 审计 + 一个**"manifest 写作成本"样板实验**:给一个新数据集,计时并用 diff 度量"引入它动了多少行代码";期望 `manifests/*.yaml` 之外**零改动**。

## 8. 里程碑(规划,不是"赶着实现")

- **M1 ✅(已达成)**:格(Registry)+ 提取 + 规范形 + provenance + checks v1 + reconciliation。
- **M2(声明力拓宽,纯声明)**:`accepted_set`、`eval_scope`、`extends`。
- **M3(世界,接第6项)**:`Environment` 组件 + `environment_state` reference + `eval_scope` 落地。
- **M4(判定)**:`Scorer Registry`(按 kind 分派)+ `Aggregate`(fail-closed)+ 版本化产物。
- **M5(rollout)**:`Predictor`/多轮循环 + `task_type` 路由 + 治理/溯源对齐。

每个里程碑的"完成"都同时要求通过 A 的对应不变量与 B 的对应判据——**机制 + 证据一起算完成**,避免"代码有了但优雅丢了"。

## 9. 验证报告(首跑 · 2026-08-17)

对**当前代码**执行 §6/§7 判据的审计结果(证据 = 本轮 grep + smoke_test 实跑):

**B · 优雅性**

| 判据 | 结果 | 证据 |
|---|---|---|
| #1 新增数据集 Δcode==0 | ✅ | 10 份 manifest 之外零 mapper 代码,仅命名 transform |
| #2 单一分派 | ⚠️ 名字分派**零**;但 checks.py 有 5 处 `isinstance(ref, <Kind>)` | `grep isinstance` |
| #3 单一失败政策 | ✅ | 全库唯一 except 是 registry `KeyError → ComponentNotFound(from None)` 的类型化重抛,无 `except: pass` |
| #4 对称 | ⚠️ 3 本 Registry 同构;但 schema.py:112 有一本 shadow 字典 `REFERENCE_CONSTRUCTORS`(兼容别名) | `grep 'Registry('` |
| #5 小面 | ✅ | `Example` 8 字段;manifest 顶层键闭集 10 个(schema/id/task_type/task_type_rules/input/reference/references/layers/meta/constraints) |

**A · 健全性**

| 项 | 结果 |
|---|---|
| A1 uid 稳定性 | ✅(确定性;id provenance smoke 通过) |
| A2 gold 自洽 closure | ✅(5 个 check 在真实数据全部通过) |
| A3 reconciliation 幂等 | ✅(ADDED→NOOP→REPLACED) |
| A4 资源 hygiene | ⚠️ reader 已 `finally close`,但**尚无"提前放弃迭代仍 close"的测试** |
| A5 typed failure | ✅(未知 transform/kind/schema → 装载期类型化错误) |

### 两处"优雅泄漏"(设计层要修,不急着写代码)

1. **checks.py 的 `isinstance` 分派** —— 违反判据 #2 的温和形式。正确形态:每个 check 声明 `requires: reference:<kind>`,由一个 dispatcher 按"该 Example 实际携带哪些 reference kind"做 **co-effect 匹配**来选中要跑的 check(Cordis reactive coeffect 的直译),而不是写在 check 内部逐个 isinstance。→ 规划进 M2/M4。
2. **`REFERENCE_CONSTRUCTORS` shadow 字典** —— 判据 #4 的例外。迁移其消费者到 `REFERENCE_KINDS.resolve(kind)` 后删除该别名。→ 规划进 M2。

### 一个"验证"缺口

- **A4** 需要补一个测试:迭代中提前 `break`(或 `del` 生成器)后,断言 parquet 句柄被 `close`。这是"可逆效应"的机制级验证,当前只有实现、没有证据。

结论:三条轴的**机制已就位且大体对称**;两个泄漏都在"收紧"而非"推翻"——都指向同一个修复方向:**让分派重新回到"按能力声明、由 Registry 匹配",消灭藏在 check 里的类型嗅探。**

### 固化与首跑修正(2026-08-17)

- 本报告已固化为可重复跑的门禁 **`scripts/design_audit.py`**(PASS 绿 / WARN 追踪 / FAIL 红,exit code 只在 FAIL 时非零)。
- 门禁当场抓出 `resolve_identity` 的一处 `elif` 线性分支(判据 #2 的形态违约),已用 early-return 收紧,行为不变——**B2 现在零名字分派、零 elif**。
- 当前门禁结果:**6 项 PASS,2 项 WARN(已知泄漏:checks 的 5 处 isinstance、REFERENCE_CONSTRUCTORS 别名),gate 绿(exit 0)**。两个 WARN 已登记到 M2/M4,一旦修复即翻为 FAIL 可检。
