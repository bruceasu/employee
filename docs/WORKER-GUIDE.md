# 员工手册

员工向控制平面领取任务、执行并回报结果。本手册按接入、准备、执行和恢复的顺序编排，后续章节提供契约、配置及技能参考。

1. [接入与启动](#getting-started)
2. [准备任务](#task-preparation)
3. [执行与人工介入](#running-tasks)
4. [排障与恢复](#recovery)
5. [协议与配置](#protocol-and-settings)
6. [技能与工作方法](#skills-and-methods)

<a id="getting-started"></a>
## 1. 接入与启动

部署现有 Python 员工可按[部署说明](../README.md#install)安装。使用平台托管时查看[工厂配置](#agent-factory)。自行开发员工时，从[最小接入流程](#worker-development)开始。

<a id="agent-factory"></a>
### Agent 工厂与外部员工


<a id="agent-factory-用户入口"></a>
#### 用户入口

`/ui/configurations` 的“专业 Worker 任务配置（高级）”用于手动准备单项任务、组合工作方法和排查准备记录。日常由秘书委派的任务无需再次在此提交。顶部数量卡片仅展示本页可选条件：已配置文件范围的计划、当前执行模型和登记过执行能力的 Worker；登记数量不是在线或兼容数量。

模型和本机 Worker 自动启动统一进入“Agent 工厂设置”，不再跳到“系统”。文件权限入口带入当前所选计划并定位“秘书连接与授权”的文件执行范围；Worker 集群入口明确用于查看已有进程的在线状态。跳转不自动保存表单或修改授权，当前任务进度仍应从关联计划的执行记录核对。

计划详情中的授权入口使用 `/ui/secretary-setup?planId=...`。旧 `/ui/delegation` 链接保留兼容跳转：带计划或秘书选择参数时转到秘书设置，否则转到高级授权页，查询参数原样保留；登录检查继续适用。跳转本身不修改授权。

平台侧边栏 **Agent 工厂设置**（`/ui/agent-factory`）集中保存默认模型、运行时和本机 Worker 自动启动方式。管理员保存一次即可，不必为每项工作编辑 `aiwde.ai.profiles`、`aiwde.ai.policies` 或手工启动角色脚本。未保存工厂设置时，继续读取原有静态模型目录，保持已有部署兼容。

秘书等待模型设置时提供直达入口，可预填秘书公开的模型名称、Runtime 和推理强度；需要在平台确认保存，不传递 API Key 或登录凭证。工厂设置通过既有平台审计表持久保存，不增加数据库迁移。默认模型选择不赋予计划、文件、命令或预算权限。

<a id="agent-factory-准备和启动"></a>
#### 准备和启动

AgentFactory 执行使用原计划的正式生命周期：`DRAFT → CONFIRMED → COMPLETED`。在当前文件、工具、预算、模型和依赖检查通过后，平台将具体执行说明、仓库、基线及方法确认为原计划的正式步骤，再准备 Worker。原临时分析草案保存为历史快照。秘书确认须使用已有、未过期且次数足够的 A05 代理权限；每次首次确认消费一次，Worker 启动等待和同一执行范围的准备重试不重复消费。没有确认授权时不能自动推进。

正式计划绑定真实的工厂任务；工作区任务须有真实文件差异与结果提交。新确认的计划在执行成功后等待独立审查通过，才标记完成并允许 Git 交付。计划所有者可在详情页的 Review records 中请求审查；审查任务使用原任务结果及其提交版本，不能由原执行 Worker 领取。授权或预算不足时须先由管理员补充，审查不扩大已有授权。审查要求修改或任务失败时，计划保持待处理；所有者可再次请求审查。已完成计划不能通过新准备请求重新执行；需要新的工作时应建立新计划。

已有正式计划不会自动补审。所有者可在计划详情页主动请求补审。审查通过前阻止新的 Git 交付，已经完成的交付记录保留。计划归档后不能再请求补审。

历史修复通过本人会话的 `POST /api/r1/authority/execution-configurations/reconcile-plan`，指定 `planId`、已有成功 `taskId`、`expectedPlanVersion` 和 `reason`。平台核对原准备、账号、真实结果及无待执行任务后，确认原计划并记录完成；此操作不创建任务、不调用模型，不修改历史任务或冒充独立审核。

1. 使用原计划、不可变基线、方法和请求标识生成准备记录。
2. 优先复用心跳有效、具备相应仓库和配置适配器的在线 Worker，包括外部实现。
3. 没有兼容 Worker 时，先核对执行政策、工具范围、预算和依赖，然后在数据库事务提交后启动 Worker 项目的 `managed_worker.py`。其源码位于 [`managed_worker.py`](../managed_worker.py)；发行包安装后位于 `workers/process-python/managed_worker.py`。启动命令为固定参数数组，不经过 shell。凭证仅通过子进程环境传递。
4. 本机 Worker 通过普通协议注册和提交能力元数据。启动前不伪造在线状态，也不把准备记录标记为正式任务。
5. 秘书收到 `WORKER_STARTING` 后跟进原请求，通过 `POST /api/r1/authority/professional-tasks/{id}/continue` 继续同一份准备记录。每次重新核对当前身份、托管、基线和政策；正式任务只有一个确定标识。GET 回执和诊断不负责启动进程或重试准备。

启动按仓库、Runtime 和工厂设置版本去重。单个启动等待兼容登记最多约 120 秒，失败不无限拉起。默认最多管理 4 个本机进程，可通过 `aiwde.agent-factory.max-workers` 调整；数量限制不会停止外部 Worker。源码安装目录不同可配置 `aiwde.agent-factory.worker-root`。进程状态页只展示固定错误码和说明，不输出异常原文、凭证或模型响应。

平台关闭时仅停止自身创建和跟踪的进程树；活动任务仍遵守平台租约与恢复规则，不将中断当作成功。外部 Worker 的启动、更新、停止继续归外部宿主管理。平台重启后先根据注册信息和心跳复用尚在线的兼容 Worker，不根据旧 PID 终止未知进程。

<a id="agent-factory-团队成员与任务分配"></a>
#### 团队成员与任务分配

通用 Python OpenAI 文字任务使用尝试专用目录，不会因同一 Plan 的文件任务占着项目锁而等待。任务详情可显示首次领取前等待、工作区准备到首轮模型请求和首轮模型调用耗时。没有相应运行记录时显示未记录。

Python OpenAI 兼容 Worker 会按实际工具结果识别停滞。只要读取带来新证据，就可以继续。反复得到相同读取结果或相同工具失败时会先提醒，仍无新证据才停止调用模型。人工补充可重置判断，工作清单更新只用于展示进度。必需检查继续按同次尝试的正式回执判断。

受控 Python OpenAI 文件任务可以使用可选的五项工作清单。任务详情显示 Worker 已报告的进度，验收以正式回执为准。清单随运行事件保留。重试时 Worker 可参考同一任务或已绑定前身的旧清单，并重新核验。

任务详情的「当前工作」显示最新执行尝试的阶段、最近记录的结果和最后联系时间，并可进入对应 Worker 工作台。可以从任务详情进入原有的中断核对。运行通道没有可见事件时，页面以任务状态为准。连接延迟表示执行状态待核对。

简单任务可填写验收说明。文件任务还可把已配置的命令选为必需检查。Worker 使用本次执行的回执核对必需项，工具记录到后续改动时会要求重新检查。任务详情可查看检查状态与回执，未通过时可从原执行重试。命令仍按原策略审批。若多条检查各自需要审批并续接执行，可把检查合并成一条配置，以便在同一次执行中完成核验。

创建团队成员会保存其职责和 Skills。任务派发后，工厂查找兼容的在线 Worker。如果没有兼容进程且开启了自动启动，工厂会尝试启动本机 Worker。「通用执行」将任务交给 Worker，不绑定团队成员。自动分配在空团队时采用通用执行。已有成员但缺少任务所需 Skills 或成员暂停接单时，任务继续等待匹配。

工作流和简单任务的长报告保存在 Worker 所用工作位置下的 .ai/handoffs 目录。Plane 显示前 4,000 个字符的摘要片段和完整报告路径。报告文件最多 1 MiB。释放 Plan 的临时目录之前，需要保留的报告请先复制出去。

Python Worker 的 API Key 和 ChatGPT 连接每次模型调用默认最多使用 200,000 个预估输入 Token。Worker 本地计算提示词、历史、工具定义和工具结果，无需为计数额外调用模型服务。接近上限时，Worker 优先压缩旧历史，保留任务原文、人工补充与最近的工具交互。模型请求记录预估用量，成功响应记录服务商报告的实际用量，费用按实际用量计算。

模型的限制更小时，可设置 `AIW_WORKER_MODEL_MAX_INPUT_TOKENS`，或设置 `AIW_WORKER_MODEL_CONTEXT_TOKENS` 和 `AIW_WORKER_MODEL_OUTPUT_RESERVE_TOKENS`（默认预留 8,192 Token）。两者均设置时取较小的输入上限。`AIW_WORKER_MAX_INPUT_BYTES` 默认 1 MiB，仍用于限制请求体大小。Codex app-server 由其自身管理上下文。

<a id="agent-factory-本机环境边界"></a>
#### 本机环境边界

Python OpenAI SDK 仅展示当前任务可用的工作区与 Skill 工具。独立文字任务仍可读取已绑定的资料与 Skill。文件访问、审批和命令执行继续由现有策略逐次核验。

工厂不会安装 Python 包、Codex 或 Git，不会登录账号或复制秘书凭证。Python 可从 PATH 查找，也可在高级设置中指定已安装解释器。

- 工厂托管的 Codex Worker 默认使用 `host-actions`：复用现有 CLI 登录，通过与秘书相同的纯模型通道返回 JSON 工具请求，由平台受控 Broker 执行文件与 Git 操作。原生 Shell、浏览器、插件、多 Agent 等工具关闭并核对其生效状态；模型进程不获得工作区写权限。无需第二次登录或手动配置专用目录。显式指定 `AIW_CODEX_GUARD_HOME` 时保留原动态工具模式及其独立受控配置要求。
- OpenAI Agents SDK 使用平台进程已有的 `OPENAI_API_KEY` 等运行环境。API Key 不保存在工厂设置表单或审计记录。
- 简单任务和工作流可显式开启「允许自主运行项目命令」。它默认关闭，只适用于启用了工作区工具的任务。Windows 上的 OpenAI Agents SDK 和 Codex 工厂 Worker 都通过受控 Broker 执行命令并记录退出状态。
- 命令使用 Worker 账号的文件和网络访问权限。请在受信任的开发环境使用。固定命令配置继续使用原有政策及适配器。
- Windows Codex Worker 能力登记接受 `win32`，沿用现有 Windows App Server 进程管理；这不代表任意已安装 CLI 版本通过协议和受控配置检查。

启动错误会显示缺少依赖、找不到程序、受控目录未就绪或具体初始化错误码。修复环境后保存工厂设置并重新准备受阻任务；已受理或结果未知的任务仍只核对原回执。

受控读取接口的 `offset` 是从 1 开始的行号，`limit` 为 1–500 行；Skill 文件仍按从 0 开始的字节偏移读取。文件缺失、版本冲突和 Git 检查失败等结果明确的错误会带着错误码和处理提示返回给模型。已确认失败的写入不算文件变更。操作结果不明时阻止后续工具调用，租约异常仍立即停止。实现角色不能仅靠非空报告认定成功：明确报告阻塞/未实施，或相对基线没有文件变更时，返回待处理结果。秘书也会拒绝将历史回执中明确声明未实施的报告显示为完成。

普通目录的任务直接使用文件工具。没有 Git 仓库且任务不能运行命令时，Worker 不向模型提供 Git 工具。发生执行中断时，在原任务页打开「核对中断并恢复」，核对本次操作并确认原 Worker 已停止，然后可重试本步骤。确认停止与重试分别记录。

`write` 用于创建新文件。修改已有文件的一处用 `edit`，多处用 `edit_many`。同一批修改只使用一个文件摘要。Worker 会先核对全部原文唯一匹配且互不重叠，再一次写入。用 `write` 覆盖已有文件时会提示模型改用编辑工具。

模型服务明确拒绝请求且本轮没有待确认的人工补充时，任务页会显示失败原因并提供重试。服务商未返回的用量仍按未知记录。响应中断或补充内容的接收结果不明时，按中断恢复处理。

Python Worker 的 OpenAI 兼容执行路径会从现有调用额度中保留最后一次请求，用于根据已记录结果生成交付报告。该请求不提供工具。未完成的工作和未运行的检查应在报告中写明。

工作流把各步结果保存在执行时间线。下一步仍收到直接前序任务的正式交接，较早的结果只带简短摘录。Python OpenAI 兼容 Worker 可通过 `read_context_source` 按需读取已校验的交接报告。

<a id="agent-factory-外部实现继续接入"></a>
#### 外部实现继续接入

外部 Worker 无须继承 Java 工厂类，也无须接受平台进程管理，继续使用现有 Worker Token 和 Worker Protocol v1：

| 环节 | 接口 |
| --- | --- |
| 注册 | `POST /api/r1/worker-protocol/v1/workers/register` |
| 能力登记（工厂任务需要） | `POST /api/r1/worker-protocol/v1/workers/{worker}/configuration` |
| 领取任务 | `POST /api/r1/worker-protocol/v1/tasks/claim` |

心跳、开始、完成、失败、停止及结果报告继续使用原协议。普通任务按原能力匹配；工厂生成的任务额外要求 `execution-config-v1`、`execution-guard-v1`、`skill-files-v1`、精确仓库能力及对应的配置/守卫协议元数据。Worker 必须消费固定配置、遵守租约和工具范围，并提交真实执行结果，不能只声明能力而省略适配器实现。

当前工厂模型支持 `codex-app-server` 与 `openai-agents`。外部实现可以使用其他语言，但执行这类工厂任务仍需实现它声明的 Runtime 与配置契约。其他已有任务和 Worker 不会因启用工厂被替换或自动停止。

<a id="agent-factory-验证范围"></a>
#### 验证范围

代码只进行离线生产编译及静态检查。没有自动运行模型、启动真实 Worker、安装依赖或验证 Windows/Unix 的完整运行流程。编译通过不代表本机登录、CLI 协议、子进程关闭和外部 Worker 互操作已经通过运行验证。

<a id="worker-development"></a>
### 开发并接入自定义员工

自定义员工可用任意语言实现。控制平面负责调度、租约、审批和任务状态，员工负责准备执行环境、完成任务并回报结果。本节给出最小接入流程，示例的模型调用和本地工具由实现自行选择。

#### 准备开发环境

准备可访问的开发控制平面，以及一个专门用于联调的员工标识。程序建议从环境读取以下配置。远程接入须使用 HTTPS，并由管理员发放与员工标识绑定的机器凭据。

| 配置 | 用途 |
| --- | --- |
| `AIW_CONTROL_PLANE_URL` | 控制平面基址，例如 `http://127.0.0.1:8080`。客户端在其后拼接协议前缀。 |
| `AIW_WORKER_ID` | 员工唯一标识。多个实例分别使用各自的标识。 |
| `AIW_WORKER_TOKEN` | 员工机器凭据。需要认证时发送 `Authorization: Bearer <员工令牌>`。 |
| `AIW_WORKER_MAX_CONCURRENCY` | 建议先设为 `1`，跑通后再增加并发槽。 |

这些是现有实现采用的启动变量。自定义员工也可以从自己的配置文件取值，最终仍须按协议传入相同字段。模型凭据由各模型后端配置，员工令牌用于接入控制平面。

#### 实现最小工作流

下列接口使用 `POST`，路径都相对于 `/api/r1/worker-protocol/v1`。带请求体时使用 `Content-Type: application/json`。

| 阶段 | 路径 | 客户端要做什么 |
| --- | --- | --- |
| 注册 | `/workers/register` | 提交 `workerId`、`runtimeType`、`capabilities` 和 `maxConcurrency`。 |
| 员工心跳 | `/workers/{workerId}/heartbeat` | 定期更新员工在线状态，空闲时也继续发送。 |
| 领取任务 | `/tasks/claim` | 提交 `workerId`。`200` 表示领到任务，`204` 表示暂时没有可领任务，等待后再轮询。 |
| 开始 | `/tasks/{taskId}/start` | 提交 `workerId` 和该次领取返回的 `leaseToken`。如果任务有批准的模型指导，按要求同时提交模型选择和版本。 |
| 任务心跳 | `/tasks/{taskId}/heartbeat` | 执行期间携带当前租约续租。有运行时会话时附上 `externalSessionId`。 |
| 完成 | `/tasks/{taskId}/complete` | 携带当前租约和非空的 `report`。按交付契约提供 `handoff` 或 `gitResult`。 |
| 失败 | `/tasks/{taskId}/fail` | 仍持有租约时提交 `failureReason`，必要时附协议支持的 `failureCategory`。 |
| 排空和下线 | `/workers/{workerId}/drain`、`/workers/{workerId}/offline` | 停止领取，等在途执行收尾，再报告下线。 |

##### 注册一个能力

以下是需求分析员工的注册请求示例。`runtimeType` 和能力必须对应实际实现，并符合待领取任务的要求。能力只能声明已实现且可用的功能。

```json
{
  "workerId": "requirements-dev-1",
  "runtimeType": "codex-app-server:requirements",
  "capabilities": ["requirement-analysis"],
  "maxConcurrency": 1
}
```

支持基本领取的客户端可以发送 `{"workerId":"requirements-dev-1"}`。如果登记了 `worker-loop-turn-v1`，领取时还须提供 `capabilitiesDigest`。摘要是已注册能力去重并排序后按 UTF-8 JSON 数组编码计算的 SHA-256。

##### 执行并回报

领取响应包含任务和执行尝试标识、`skillRef`、`instruction`、`requiredCapabilities`、租约及有效期。使用任务声明的工作位置和冻结输入。遇到实现不了的任务契约时，报告明确原因，避免执行未经支持的操作。

一项报告任务的完成请求可以是：

```json
{
  "workerId": "requirements-dev-1",
  "leaseToken": "<本次领取返回的租约令牌>",
  "report": {
    "verdict": "PASS",
    "summary": "已完成分析，结论和待确认事项如下。"
  }
}
```

`report.verdict` 可为 `PASS` 或 `REPAIR_REQUIRED`。后者适用于任务已得出可交付的判定，但结论要求补正。执行本身失败时使用 `/fail`。Git 交付物按任务契约返回，只有确实生成修订时才填写 `gitResult`。执行说明和审批范围由任务决定，技能、模型输出和工具响应都不能自行扩大授权。

##### 处理租约和停止

- 员工心跳和任务心跳分别发送。租约丢失时停止活动并停止提交结果。令牌不写入常规日志。
- 如果任务心跳返回 `stopRequested: true`，请求停止当前模型和工具。在确定活动操作已经结束后调用 `/tasks/{taskId}/stop-acknowledgement`，提交 `workerId` 和 `leaseToken`。
- 提交终态时若连接中断，先核对控制平面记录。响应丢失不能说明任务执行失败，也不应触发整项任务重跑。

<a id="worker-examples"></a>
#### 参考实现

从仓库根目录进入 `workers/demo-workers/<示例目录>`，再执行示例的构建和启动命令。

| 示例 | 适合参考的内容 | 从哪里读 |
| --- | --- | --- |
| [Go 员工](https://github.com/bruceasu/aiw-de/blob/develop/workers/demo-workers/demo-worker-go/README.md) | 使用 Go 标准库 HTTP 客户端接入协议，管理续租、工作区和结果交付。 | [`main.go`](https://github.com/bruceasu/aiw-de/blob/develop/workers/demo-workers/demo-worker-go/main.go) 的 `Client`、`slotLoop` 和 `executeTask`。 |
| [TypeScript 员工](https://github.com/bruceasu/aiw-de/blob/develop/workers/demo-workers/demo-worker-typescript/README.md) | 将员工生命周期与模型适配分开，处理执行槽、停止和交接。 | [`src/index.ts`](https://github.com/bruceasu/aiw-de/blob/develop/workers/demo-workers/demo-worker-typescript/src/index.ts) 与 [`runtime-core/attempt.mjs`](https://github.com/bruceasu/aiw-de/blob/develop/workers/demo-workers/demo-worker-typescript/runtime-core/attempt.mjs)。 |
| [Python 模型接口示例](https://github.com/bruceasu/aiw-de/blob/develop/workers/demo-workers/demo-python-with-openai-agents/README.md) | 验证 Responses API 的文本响应和函数调用。这个示例无需注册员工。 | [`agent_worker.py`](https://github.com/bruceasu/aiw-de/blob/develop/workers/demo-workers/demo-python-with-openai-agents/agent_worker.py) 和 [`test_tool_call.py`](https://github.com/bruceasu/aiw-de/blob/develop/workers/demo-workers/demo-python-with-openai-agents/test_tool_call.py)。 |
| [Java 项目部署流程示例](https://github.com/bruceasu/aiw-de/blob/develop/workers/demo-workers/demo-deployer/README.md) | 看 TypeScript 进程怎样为部署请求验收、打包和复制产物，由控制平面组织任务依赖。 | 示例的部署流程和各进程启动说明。 |

也可以直接读 [Python 员工的生命周期实现](../aiw_worker/worker/process_worker.py)。这个实现启动时无需选择专用角色，领取任务后再根据场景和冻结配置加载技能及工具。

#### 联调顺序与扩展能力

1. 先实现一项报告任务，启动员工，在控制台的「员工」页核对在线状态和能力。
2. 由开发控制平面创建匹配该员工技能和能力的任务，核对 `claim → start → heartbeat → complete` 的状态变化。
3. 再验证空队列、执行失败、停止以及租约丢失。日志用 `workerId`、`taskId` 和 `attemptId` 关联。
4. 基本协议跑通后，再按需接入工作目录和交接、固定技能文件集、模型配置或受控工具。每项能力都按对应契约单独实现并验证，再登记给控制平面。

| 主题 | 资料 |
| --- | --- |
| 字段、状态和 HTTP 接口 | [控制平面接口实现](https://github.com/bruceasu/aiw-de/blob/develop/src/main/java/me/asu/aidev/worker/protocol/http/WorkerProtocolV1Controller.java) |
| 员工的任务处理和安全边界 | [员工公共执行契约](#runtime-contract) |
| 工作目录、输入与交接 | [执行位置和交接协议](#plan-locations) |
| 读取冻结技能文件 | [员工技能文件集](#skill-files) |
| 工具授权和宿主执行 | [受控执行指南](#execution-guard) |
| 连接、模型和运行预算 | [员工环境变量](#environment)与[运行维护说明](#operations) |

<a id="task-preparation"></a>
## 2. 准备任务

先确定要达成的结果、执行位置和交付形式，再选工作方法与模型。需要固定技能或版本时，参考[技能与工作方法](#skills-and-methods)。文件和工具的执行条件见[受控执行](#execution-guard)。

<a id="execution-configuration"></a>
### 任务准备与工作方法


FD-030补充：平台Skill改为固定文件集，Claim新增`skillFiles`，并要求`skill-files-v1`；原Asset/config文本摘要保持不变。入口与辅助文件分别加载，动态配置不要求预装本地Skill库。详情见[平台Worker Skill文件集](#skill-files)。

本合同为 `aiw.execution.config.v1`，首期消费实现是 Python 的 OpenAI Agents 和 Unix/WSL Codex App Server。配置是职责、方法、内容引用和工具需求，权限仍由 [执行授权合同](#execution-guard) 决定。Go/TypeScript 保留既有任务能力，不广告或领取新配置任务。

<a id="execution-configuration-使用路径"></a>
#### 使用路径

1. 在授权页面绑定当前身份，确认目标与工具范围；默认仅记录预算和费用，预算及定价可选，显式 enforce 模式才要求完整配置；使用新运行库，不导入或删除旧数据。
2. 部署兼容 Worker：设置 `AIW_EXECUTION_GUARD=true`、`AIW_DYNAMIC_CONFIG=true`，以及原有机器凭证、仓库、Runtime 和后端配置。机器凭证不进入模型上下文。默认 launch role 仍用于旧任务，新任务逐次使用固定配置，不以 launch role 固定其职责。
3. 打开 `/ui/configurations` 的“准备任务”：选择关联计划和工作方法，描述目标/范围/完成标准，再选择工作仓库和已批准模型。计划来自当前账号已经确认的执行政策，政策版本自动保留；仓库只取自该政策。固定代码版本只从本计划已知步骤/任务带入，无法确定时需明确提供完整 Git 提交，页面不会运行 Git 或猜测 HEAD。真正依赖上游成果时，再展开可选设置，勾选当前账号同仓库的已完成任务。
4. 准备只做目录匹配、内容/引用/能力/政策校验，预算按部署计量模式处理；无模型、命令、进程或网络调用。成功时，PREPARING→READY、配置绑定、业务任务创建和固定上下文在同库事务提交。未就绪不创建可领取任务，也不增加业务任务消耗。
5. 页面以结果卡片说明任务已创建或具体缺口，不打印返回 JSON。准备成功后展开“查看当前任务进度”，按本次任务编号读取正式状态，点击“刷新此任务进度”更新；准备记录的 READY 只表示创建成功。关联计划链接只查看计划定义，不代表它包含这项配置任务。到“准备记录”载入原记录继续处理：相同内容保留原意图版本并使用服务器当前准备世代，修改内容才建立下一版本。内部 ID/版本/世代无需人工填写；普通刷新不覆盖草稿或原引用，“更新选择项”才明确采用新的政策/模型选项。

   结果未知时先刷新查原记录，必要时显式重试同一原对象，不自动换 ID/重放。READY 重放返回原任务，技术 Attempt 不重复创建业务任务或重置消耗。

<a id="execution-configuration-自定义工作方法可选"></a>
#### 自定义工作方法（可选）

角色现在也可从空白或默认模板组合：进入 `/ui/configurations?view=roles`，配置职责、共享技能、角色内步骤和整体交付要求，再预览、保存并选用于准备任务。内置角色仍可直接使用；业务角色不再必须来自固定模板。使用及单Worker流程边界见[组合角色](https://github.com/bruceasu/aiw-de/blob/develop/docs/current-zh/WORKER-CAPABILITIES.md#composable-roles)。

设计、架构、领域建模、诊断、冲突修复、研究、交接、教学与文章编辑也可作为附加 Skill。最多选六项，不会替换基础职责或增加工具权限；用途和组合示例见[附加技能配置指南](#optional-skills)。

原型制作可在这里勾选附加 `prototype` Skill，配置给现有 AI Worker；无需新增 Worker 类型。UI/逻辑原型的制作、预览权限与交付说明见[原型制作技能](#optional-skills-原型制作)。

普通任务直接使用默认方法即可，不需要先组合 Skill。只有默认方法不够用时，切换“自定义工作方法”：

1. 选择基础方法和已确认范围中的仓库，勾选额外 Skill/本仓库参考知识，填写可选工作说明。基础方法自带的 Skill 不重复加入；模型、读取、搜索、Git、问答及必要的写入/命令需求按原方法推导。
2. 点击“预览工作方法”，核对基础方法、产出、仓库、引用和工具需求的中文摘要。找到相同方法时直接复用；否则点击“保存此方法”，保存的是该次预览返回的原候选。修改输入后必须重新预览，在途旧响应不能覆盖新输入。
3. 点击“用于准备任务”，再回到任务表单核对计划、同一仓库和模型，明确准备。保存方法不自动创建任务，不调用模型，也不授予任何工具或执行权限。

没有可引用资料时，可在下方展开“添加参考资料或 Skill 说明”，填写名称、仓库、类型和明确选定的正文。名称作为标题一起保存，引用、初始版本和摘要由页面生成；已登记内容不可原地修改。选择项只返回当前账号/仓库的资料元数据，不输出私人正文；旧无标题材料使用引用名，不截取正文作标题。

“准备任务”“准备记录”“自定义工作方法”切换显示。页面使用现有 Web Console 外壳，不再要求手写 Assembly/Candidate/Intent JSON，也不显示预留但尚不能执行的职责目录。确认成功后的列表刷新失败会保留实际成功结果和精确引用，不把它描述为未保存。

默认主方法静态派生自现有 11 份 Python TOML Profile；原 9 个 Skill 包加上 prototype 和 FD-040 九项附加技能，共 19 包。十一份主方法保持九字段方法和现有工程输出协议。`src/main/resources/execution/software-catalog.json` 是受审内容快照，不在启动时抓取外部材料。原 Profile/Skill 更新不会静默改写已有配置；更换快照需新版本和摘要。

默认 verifier/integration-verifier 声明 COMMAND 需求，没有独立命令许可和兼容 Linux/WSL 隔离适配器时保持阻塞。

<a id="execution-configuration-不可变引用及职责边界"></a>
#### 不可变引用及职责边界

`PreparedConfigRef={id,revision,digest,protocol,resultKind,skills[{ref,version,digest}],knowledge[{ref,version,digest}],toolRequirements}`。Skill 和知识都有明确版本；知识另有 Owner、仓库访问范围。配置正文只引用平台已登记对象，正文和内容摘要一并固定；引用不接受下载 URL 或新可执行工具。

`Payload={configRef,contentJson,workerCapabilities}`。digest 是 contentJson 原始 UTF-8 的 SHA-256；消费方先核对原文摘要再解析封闭字段，不通过重新序列化猜测摘要。正文包含声明式 Candidate 和实际选定的 Skill/知识内容。任务事实、目标和上游 Attempt 来自固定 WorkTask/TaskInput，不写成永久 Skill。

知识归知识管理职能，生产材料和消费材料不改变其治理归属。本期登记的是用户明确选定、具有当前 Owner/仓库范围的内容版本，不读取秘书私库、完整聊天、私人 policy 或凭证。既有 KnowledgeDocument 仍保存完成事实；这里不另建长期记忆或私人知识库。

十项职责中仅软件方法模板可执行；Agent Factory/知识治理服务与 Worker 模板是否实现分别说明。需求评审处理需求；行为审计保持预留，不能把代码审查改称行为审计。业务监测与安全处置分别授权，均未因目录预留而实现。常驻、按需拉起及闲置回收未在本期决定。

<a id="execution-configuration-匹配组合和声明式候选"></a>
#### 匹配、组合和声明式候选

先使用精确配置引用或语义完全匹配的既存配置。`propose` 根据已登记默认方法、额外 Skill、知识及方法说明生成可审阅的声明对象：能复用时返回 EXACT_REUSE；否则返回 SKILL_COMPOSITION 或 DECLARATIVE_CANDIDATE。此处是确定性的声明装配，不暗中调用模型。模型产生的候选也必须经过相同保存和校验入口；不会获得新的可执行工具或权限。

Assembly 字段为 id、revision、repositoryRef、category、defaultRole、additionalSkills、knowledge、toolRequirements、methodInstruction（可空）。

输出 Candidate 包含 id/revision/ownerId/repositoryRef/category、九字段 method、skills/knowledge、toolRequirements、outputContract、source。primary/protocol Skills 必须与实际登记集合相符，包含 engineering-artifact-protocol；

resultKind 为 REPORT/VERDICT/WORKSPACE，readOnly 与其一致。

FD-041 为原 propose/candidates/state 增加显式 `kind=role` 分支，接收闭合的角色定义或固定引用；缺省 `kind=method` 保留上述合同。组合角色编译为原九字段Method和Candidate，私有Skill包保存入口及role.json；不向Worker的封闭v1 JSON添加字段。原state追加当前Owner的roles名称/引用摘要，供人类名称显示。

角色级delivery进入原outputContract，步骤completion单独保留。专业模板的输入/来源/产出限制不会因组合取消。

候选和知识版本只能由当前认证人类在其范围内登记。平台计划消费者可在自己的正式版本/控制事务中调用内部 `prepareAuthorized` 端口，必须对应已经确认的执行政策和 Owner；内部固定上下文端口不另授予权限，也没有机器 HTTP 写入口。后续问答/图拥有者消费正式继续事务；配置绑定可原样继承，问题或图的有效绑定仍由所属模块更新。

<a id="execution-configuration-能力和模型"></a>
#### 能力和模型

`WorkerCapabilities={protocolVersions,runtime,adapterVersions,platform,resourcePolicyDigest}`。登记同时要求实际受控适配器预检，记录实际 SDK 版本、适配器源码摘要或 Codex 协议摘要，不按版本号放行。基础 Worker 重新登记会先失效旧能力元数据，防止两次登记之间使用旧证据领取。繁忙但兼容的在线 Worker 不等于不兼容，容量仍由正式 claim 检查。

claim 在与 Lease/Attempt/额度预留相同事务固定所选能力元数据。Python 在 start 前重新计算本地能力摘要；start 固定已批准 AI Profile 的版本及参数，每次执行只使用该配置中的精确模型，不读取 Step 偏好覆盖或自动切换模型。start 后复核固定配置与输入，创建本次 Agent；两种后端继续通过相同 broker 执行工具。Profile/Skill/知识不能扩大已确认范围，未声明工具也在实际 broker 路径拒绝。

新配置任务要求 `execution-config-v1`、`execution-guard-v1` 和精确 `repo:` 能力；准备与 claim 使用相同完整要求，不沿用旧 flexible-work-v1。配置消费方严格核对 configuration/skill/knowledge 的完整引用集合与摘要；额外正式问题/checkpoint 等引用继续由 guard 固定、由来源消费者登记和校验，不能用于替代或隐藏缺失的配置引用。

每次任务单独建立上下文、Agent、工作区和本次回执，不缓存上一任务的专业配置或私有会话。取消、丢失 Lease 或进程退出仍按执行合同确认；UNKNOWN 保留资源，不能借配置切换释放或重用未确认执行。

<a id="execution-configuration-接口与原因码"></a>
#### 接口与原因码

人类 POST 接口在 `/api/r1/authority/execution-configurations/`：`assets`、`candidates`、`propose`、`prepare`、`state`。使用当前会话、CSRF、Owner 和 operator 角色，封闭 DTO 及 32 KiB 请求上限。候选只传引用，大目录在服务器受审静态资源中。

FD-034 为 `state` 增加只读 `uiOptions`，保留原返回键和所有写 DTO：当前 Owner 的计划/政策、可选仓库/已知基线、完整配置引用、准备原输入、同仓库上游选项和资料元数据，以及与准备入口共用筛选的已批准模型。内置公共 Skill 可引用；个人资料和准备输入按 Owner 隔离。页面内部装配原协议，不增加新的权限、数据库表或自动业务请求。

机器 POST `/api/r1/worker-protocol/v1/workers/{workerId}/configuration` 登记 WorkerCapabilities，使用现有机器 token；任务领取载荷增加可空 executionConfiguration，旧任务保留原行为。新配置不能派给未声明协议的 Worker。

Preparation 字段为 intentId、intentVersion、generation、state、configRef、errorCode、taskId、missing、recoveryActions。

Intent 包含 intentId、intentVersion、expectedGeneration、planId、policyRevision、repositoryRef、baseRevision、instruction、dependencies、runtime、aiProfileId，并且 defaultRole/configRef/candidate 三选一，其余显式为 null。

封闭原因码：INVALID_CONFIGURATION、UNSUPPORTED_RUNTIME、PREPARATION_FAILED、NO_COMPATIBLE_WORKER、AUTHORIZATION_REQUIRED、BUDGET_CONFIGURATION_REQUIRED、SOURCE_CHANGED。已知缺口给出修正、重新准备、接入兼容 Worker 或处理明确授权申请的动作；

预算缺口仅在显式 enforce 模式阻止准备，默认 record-only 不要求预算申请；不自动安装、登录、下载、扩大资源或改用其他后端。

配置版本、准备状态、员工和尝试快照用于追溯。

<a id="running-tasks"></a>
## 3. 执行与人工介入

在工作台查看原执行与输入回执。员工提出正式问题时，在对应任务、秘书或已绑定的 Telegram 会话里作答。

<a id="workbench"></a>
### 员工工作台


普通任务和工作流 TASK 节点可明确勾选“在此工作目录处理文件”；未勾选仍只读。文件任务复用同一执行循环、过程记录、问答和停止协议。它不要求 Git，也不自动授权其他主机路径；实际命令能力仍取决于已有适配器和明确授权。

“受控命令（高级）”填写已有 GuardContract.Command 格式的 JSON 数组；默认 `[]`。例如 `[{"id":"status","argv":["git","status"],"cwd":".","permissionProfile":"workspace","timeoutMs":10000,"outputBytes":65536,"memoryBytes":268435456,"processLimit":16}]`。

这会要求已接入的 Linux／WSL 命令适配器，危险命令继续走原确认流程；不会开启 Windows 或本机工厂的命令能力。配置在保存、启动和节点调整时保持冻结，Worker 只能使用这些明确的命令 ID。

Worker 的 `.ai/handoffs/.../manifest.json` 汇报实际 workingDirectory、报告摘要和 deliverables 元数据，不上传修改后的正文。连续节点通过真实上游任务引用读取这些交接；工作区任务的报告也显示实际工作目录。单文件删除保存在共享 Plan 目录的 `.ai/trash/<trashId>`，可用 restore 工具恢复到原相对路径，恢复不能覆盖现有文件。失败保留现场，临时目录沿用原明确清理流程。

FD-044 沿现有 Worker、固定技能、角色编译和受控工具补充 Pi 调研中的九项机制。没有安装 Pi 或增加 Worker 类型，没有新增费用或执行预算门禁。

<a id="workbench-入口与执行阶段"></a>
#### 入口与执行阶段

打开 `/ui/configurations?view=workbench`，或从组合角色、执行记录、自定义工作方法及任务详情进入。选择当前账号最近 100 个有计量记录的尝试，无须填写内部 ID。“执行情况”“补充与排队”“探索方案”切换显示；手动刷新，不自动运行任务。

阶段与工具详情来自已有记录，并显示读取时间。模型一轮文字结束后可能还有工具与收尾，完成/失败始终以原平台 Task/Attempt 为准。停止请求不是已停止，陈旧上报不能当作当前细分状态。

Python OpenAI 兼容 API Worker 会识别连续重复的同一只读工具调用及相同结果，并在下一次模型请求中提醒其重新考虑下一步。该提示不阻止工具，也不表示任务一定停滞；记录保存在本次尝试的本地证据中。已打开运行通道且 Plane 支持该事件时，工作台也会显示提示；旧 Plane 和未打开通道的执行只保留本地记录。它不覆盖其他停滞形式，也不会自动切换模型或思考强度。

可写任务准备报告通过且还有模型调用预算时，若本次模型工具记录中没有观察到修改或可能产生副作用的操作，Worker 会要求模型再核对一次完成条件：继续必要的工作，或说明无需修改的依据、尚未完成的事项。这是一次有界提醒，不把缺少修改视为失败或证明任务已完成；如调用过无法判断副作用的工具，不做这种推断。Plane 支持时，工作台显示这次核对；其他情况保留本地记录。仍以交付结果和实际验收判断质量。

<a id="workbench-补充和排队"></a>
#### 补充和排队

新的执行中输入由主动开启工作台的 **Python API 受控 Worker** 提供。

1. STEER 在下一模型请求的安全边界补充当前工作；FOLLOW_UP 在当前 SDK 运行产生报告后、正式结果收尾前继续。
2. 两种方式都属于原 Task/Attempt、角色与指令版本，保留原权限、总体期限和实际模型总调用上限。换目标、换范围继续走正式指令修订，不靠补充文字换权限。
3. 收据区分 QUEUED、RESERVED、DELIVERED、CANCELLED。只可撤回 QUEUED；RESERVED 已被 Worker 领取。DELIVERED 要求该批次绑定的原 MODEL 操作成功，不代表理解、完成或独立验收。
4. 提交响应未知时先核对原收据，再明确重试相同原请求。未知模型/工具结果不自动重放，原尝试结束后未执行内容不自动转到另一尝试。
5. 输入领取与最终封口有事务边界：有输入则继续领取；没有待领取/未确认批次、活动/未知操作才封口。封口后拒绝新输入，不默默重启任务。

补充文字不能撤销已发生的操作。正式问答让出任务时停止新增模型请求，原问答续行合同保持。

<a id="workbench-方案探索与比较"></a>
#### 方案探索与比较

保存方案名称、问题、做法和依据，可选同任务父方案，附上本次尝试已有的结果版本。勾选两至三个方案比较；采用/放弃均保留原因、操作者和时间，展开来源可回查本方案全部选择记录。父引用不可改，父子同 Owner、同任务；新选择不覆盖旧结论。

“带入补充草稿”只填输入框，核对长度后再明确提交。记录、比较和选择不自动启动模型、不切换底层 transcript、不回退文件。它提供可回查的 A/B 记录，不增加平台任务状态。

<a id="workbench-共享能力包"></a>
#### 共享能力包

在角色编辑步骤中展开“将本步技能与做法保存为能力包”，填写名称，明确是否需要写入或命令，再保存。它复用固定技能引用和“本步做什么”；执行条件及完成标准仍属于当前角色。

其他角色可在同仓库导入为新步骤，重新设置条件、交付并预览。需要写入的包须与 WORKSPACE 产出相容，原专业技能/六技能/八步等检查保持。工具需求只是声明，不授予权限。

定义 `aiw.capability.pack.v1` 使用原 Owner/仓库范围的不可变 knowledge 资产。系统生成标识，响应未知按原请求核对，不覆盖原版本。包不包含可执行插件、安装命令、模型路由或任意工具定义；普通知识不因名称前缀相似被隐藏。

<a id="workbench-技能历史与结果"></a>
#### 技能、历史与结果

三语言 reader 继续校验完整冻结文件。主技能、工程协议及无法可靠提取描述的入口保留全文；其他已选技能先给摘要/版本/目录，使用前须用 `read_skill_file` 读完原 SKILL.md。没有“最新同名目录”回退或新增脚本权限。

Python API 按字节安全边界压缩旧可见历史，保留完整 call/result 配对、近期消息、固定 instructions 和已认证补充指令的精确原文。摘要是派生数据，带来源；原可见数据在本次尝试内存中，可通过 `read_context_source` 分页回查，不归档隐藏推理。

摘要使用原已选模型、受控 MODEL 计量、期限和实际总调用次数，最多两次压缩，不换模型或续次数。无安全切点、源容量不足、摘要失败或仍放不下时明确失败。字节安全限制不是精确 token 窗口或财务预算。

小工具结果保持原结构，大结果给完整有效的模型 envelope、摘要与分页入口；不截成损坏 JSON。完整数据与模型预览分开。容量不足明确 `fullOutputAvailable=false`，不能为找回输出重复副作用。内存源在运行结束清除，不是持久云端日志；工作台只展示受控操作元数据，默认不上传原始日志或仓库正文。

<a id="workbench-实际支持"></a>
#### 实际支持

| 后端 | 渐进平台技能入口 | 新实时输入 | 历史与工具基础 |
| --- | --- | --- | --- |
| Python API 受控动态配置 | 支持 | 本次 session 开启后支持 | 新可回查压缩、大结果源；复用 Broker 原操作锁、授权和收尾 |
| Python API 原独立模式 | 有平台文件集时支持 | 不提供 | 有上下文源与压缩，不因此获得平台 guard/config 能力 |
| Python Codex App Server | 支持 | 本次不提供 | 原资源读取、问答、取消和受控工具路径 |
| TS/Go 已支持文件集的 API/App Server | 对齐 | 本次不提供 | 保留 TS 可选压缩、资源协调及其他后端真实能力 |
| 原 TS/Go Codex CLI | 原合同不支持 | 不提供 | 不通过新名称伪称支持 |

Broker 原可重入锁覆盖整段读改写、命令/Git；原独立 API 保留 ToolContext 锁，TS 保留原资源协调。没有新增跨进程锁保证。执行扩展点是可信运行时的 begin/execute/finish/unknown/settle，不允许 Skill 自行安装可执行钩子。

<a id="workbench-协议发布顺序与证据"></a>
#### 协议、发布顺序与证据

人类复用 `execution-configurations/state|candidates` 明确 kind；原 method/role/observations 保留，默认 state 仅追加 `capabilityPacks` 索引。机器复用 `execution-context/read?kind=workbench`，严格校验 RUNNING Task/Attempt、live Lease、无 stop request、原版本和服务器 Owner。

原 fixed 读取、会话/CSRF/操作角色及工具授权保持。

升级时先更新控制平面，再更新并登记员工。回退前先停止新交互，核对未确认的批次并保留原数据。

算法参考 AIW-DE 仓库中的 [FD-005 context.mjs](https://github.com/bruceasu/aiw-de/blob/develop/workers/demo-workers/demo-worker-typescript/runtime-core/context.mjs)，复用其中的安全切点与可见来源思路。TypeScript 示例保留了 [Pi 来源记录](https://github.com/bruceasu/aiw-de/blob/develop/workers/demo-workers/demo-worker-typescript/runtime-core/SOURCE-PROVENANCE.md)和[参考许可](https://github.com/bruceasu/aiw-de/blob/develop/workers/demo-workers/demo-worker-typescript/runtime-core/THIRD-PARTY-NOTICES.md)。

SDK 概念核对使用 [OpenAI 官方结果与状态](https://developers.openai.com/api/docs/guides/agents/results)、[运行与流式结束](https://developers.openai.com/api/docs/guides/agents/running-agents)：本地续行用 `to_input_list()`，流结束后处理报告。当前环境缺对应 Python SDK 源码，具体 provider/ModelSettings 兼容仍需运行证据，官方文档不等于本系统运行通过。
<a id="workbench-定时安排"></a>
#### 定时安排

任务页面可直接“安排文字工作”，已保存工作流旁可选择“定时安排”。Plane 保存当前内容快照、浏览器时区和首次时间，支持指定时间、每天、每周；后续编辑原工作流不会改写安排。首期只运行文字工作流，不增加文件或命令权限。秘书仍保留独立的本地单次安排，不要求连接 Plane；“暂停自动处理”只暂停后续自动启动，当前工作、聊天和既有委派的状态查询继续，单次执行仍由自己的暂停／取消按钮控制。

安排由 Spring 扫描、数据库事务和原触发时间去重，操作系统只负责启动和守护 Plane。错过执行分钟、上次未结束或失败未核对时，安排等待决定，不自动补跑。暂停／停用安排不停止当前执行；“执行一次”“跳过”“改期”和“已核对，恢复安排”作用于安排本身，当前工作的停止在原执行页面处理。

工作台显示执行状态和原尝试的操作记录。看到「执行中断，结果待核对」时，按[中断后核对与恢复](#operations-中断与恢复)处理。

<a id="formal-questions"></a>
### 工作问题与人工控制


控制台、个人秘书和已绑定的 Telegram 私聊共用 `aiw.questions.v1` 正式问题 ID。已有成果的提问继续使用原入口。回答沿用原任务的执行授权。

<a id="formal-questions-控制台使用路径"></a>
#### 控制台使用路径

1. 打开“工作问题与人工控制”，选择当前账号已配置执行范围的计划。计划可显示已有目标标题；没有可选计划时，从授权页确认范围。页面不会要求手工输入内部问题或版本。
2. 在“问题收件箱”查看待回答问题，选中后阅读上下文、回答要求及原答；可切换等待推进、处理记录或全部，也可按文字/编号查找。专业问题直接填写文本，建议选项只填入草稿，不自动提交。具体授权申请以中文维度、增加量和累计上限展示，使用明确批准/拒绝按钮，不直接显示机器 JSON 或要求输入命令。
3. 提交后以正式记录区分已回答、等待推进、已生效或失效。只有未生效的秘书回答提供带原因的显式覆盖；人类原答和已生效决定不可改写。普通刷新保留本页草稿及原问题/回答版本；若版本变化，先核对当前问题，再明确采用新版本。浏览器关闭后的草稿恢复不在此页提供。
4. “任务与人工控制”显示实际任务、人工暂停、停止请求和停止确认。取消需确认目标计划；点击取消不代表进程已经停止。默认 record-only 只显示使用记录，不呈现手动额度追加表单；部署 enforce 时才在高级区域提供原有申请能力。数值或版本超出浏览器安全整数范围时禁止相应提交，不展示舍入后的伪精确额度。
5. 需要私聊时，切换“Telegram 通知”，核对并绑定个人用户/私聊标识；该绑定在当前账号的所有计划共用，改绑/解绑会使全账号旧关联失效。绑定不代表 Bot 已启用。回收件箱逐题明确发送；最近送达处可打开当前计划对应问题。READY/SENDING/UNKNOWN 或仍有效的 DELIVERED 阻止重复发送，UNKNOWN 不因过期解锁。接口仅返回全账号最近 100 条；达到上限时页面保守暂停新发送，避免遗漏旧记录后重复消息。

三个分区切换显示并支持键盘导航，使用现有 Console 主题。页面按捕获计划和读取序号丢弃旧响应；写入期间冻结计划选择与重复按钮。连接中断、服务 5xx 或无法解析写响应时保留精确原请求并暂停新写入，先刷新同一计划核对。只有查到原回答 messageId 或原申请 requestId 对应记录才确认已记录；未查到不等于失败。回答/额度申请可显式重试同一原 body；控制、绑定和送达不提供一键重放。人类也可在读取正式记录后明确结束此次核对，再自行决定下一步。

已确认写入后的刷新失败单独提示，不将保存成功描述为失败。通知读取失败时仍可查看/回答已读取问题，通知写入暂停。

FD-035 仅改变 Console 呈现、只读标题及模式变量，原 API/权限/消费/停止语义保持。静态审阅及编译不代表实际浏览器、数据库、会话或 Telegram 联调通过；运行平台需更新并重启以应用新模板/脚本。

同一 owner 的当前操作角色或审批角色可以读取问题和管理自己的私聊绑定。普通专业回答/送达及执行控制要求操作角色；具体授权申请的创建、回答/送达要求审批角色，绑定本身不授予任何业务动作。界面只显示当前角色可提交的回答入口，服务端仍按正式问题种类重新检查。

普通问题状态为 OPEN → ANSWERED → APPLIED；取消或来源被替代后为 SUPERSEDED。每次回答保留原文、actor、channel、messageId 和 answerRevision。消息重复返回原回执；不同回答冲突。当前人类可以在 APPLIED 前填写原因及精确 answerRevision，显式覆盖秘书回答。已生效回答不被晚到消息改写。

<a id="formal-questions-临时提问与接续"></a>
#### 临时提问与接续

Python 两种后端提供 `ask_question(question, context, options, answerRequirements)`，仅在配置声明 QUESTION 且原始和当前政策都允许时接纳。broker 关闭新工具准入，排空已接纳调用，在已有 Git 许可下提交最终本地 checkpoint，再登记问题和 yield。任务为 YIELDING，保留 Lease/容量；

模型、工具及子进程确认静止后 ack，才转 WAITING_INPUT、Attempt YIELDED 并释放容量。未知操作、断线或无停止确认保持占用及 UNKNOWN，不能报告成功。

回答可提前保存。唯一消费者在当前控制、预算和真实 yield 允许时，在同一事务创建续行、绑定原配置及固定上游输入/回答/checkpoint、写 lineage 和 APPLIED。原任务变为 CONTINUED，其真实历史保留；它不等于完成。续行计入 TASKS，不消耗业务回跳额度。软件任务从登记 checkpoint 的固定提交继续，不依赖原模型会话。

checkpoint 保留于指定本机 Git 对象库及隔离工作区。Worker 广告 `checkpoint-store:<主机及规范仓库路径摘要>`；续行仅增加源 checkpoint 的精确存储要求。另一 Worker 或重启进程必须使用同一持久对象库，凭精确 Lease 从 `/tasks/{id}/questions/checkpoints` 取回固定记录并核对实际提交。不同主机/克隆不满足该能力；缺失提交失败关闭，不自动 fetch、下载、上传或复制任意 URL。

运维不得在等待问题时清除该对象库、分支或工作区。只读任务不允许通过 checkpoint 增加写入。

LEGACY_PLAN_TASK 是现有受控来源，封闭支持 configured-plan 和 flexible-plan。两者验证真实 policy/context/task/Attempt；configured-plan 验证注册配置，flexible-plan 另验证 WorkflowPlan 与逻辑槽。WORKFLOW_GRAPH_EXECUTION 只通过 FD-026 注册的 resolver；未注册明确拒绝，不接受自由 sourceRef。

图 ask 的创建、推进由 FD-026 接入本服务，不创建另一份问题状态。

<a id="formal-questions-原生工厂的-location-checkpoint"></a>
#### 原生工厂的 location checkpoint

显式绑定 Plan Owner 的默认原生 Codex 工厂任务使用 `aiw.questions.v2`、`NATIVE_PLAN_TASK` 来源和 `questions-v2` 能力。入口是 Worker 工作台的“原生工厂计划”，绑定必须早于实际执行；绑定不等于授予工具权限。未绑定任务与 v1 Git checkpoint 保留各自协议。

v2 checkpoint 包含固定 location、运行配置摘要、不可变 handoff 引用/摘要和 `handoff-store:<摘要>` 存储亲和性，Git 信息可选。CP 仅核对来源、Owner、租约、版本和摘要，不检查目录/文件。Worker 保留报告与工作树摘要，确认实际静止后调用原问题端点 `ack?version=v2`；只有平台确认后才释放容量、进入 `WAITING_INPUT`，不能把阻塞报告视作任务成功。

原生运行 availability 的 `checkpointRequired` 由 CP 查询正式 successor 绑定后声明；不以通用 `questions-v2` 能力推断任务来源。Worker 校验该声明与实际 checkpoint 集合一致后才执行模型。

确认答案由同一正式问题消费者推进一次，successor 保留原技能、目标、配置与模型政策。Worker 必须从固定 checkpoint 恢复；源目录改变、配置/存储不匹配或停止结果未知时暂停自动推进。没有新回答的旧任务不能通过普通重试继续猜测。原生单次执行的暂停/继续/取消在 Worker 工作台，整个 Plan 仍使用既有 Plan 控制；问答页不会伪造缺失的执行策略。实现与验证边界见 [Worker 工作台](#workbench)。

<a id="formal-questions-秘书与隐私"></a>
#### 秘书与隐私

秘书的 `/questions?planId=...` 使用专属凭证、当前进程 boot、enablement 和明确 PLAN 读取范围。私人 UI 先显示本次选择的目标、必要上下文及原始回答；第二个明确提交动作才排入私人 outbox。私人聊天、策略、模板、凭证不自动投影。

`/question-replies` 使用 `{envelope, projectionJson}`。UTF-8 原始 projectionJson 的 SHA-256 放在唯一 evidence `question-projection:<digest>`；先无效果地登记，再在既有 action admission 事务中按同一 requestId 读取。登记绑定平台实例、owner、个人 Worker、世代、平台/个人 boot 及原信封；冲突拒绝。

A19_ANSWER 的参数为明确的 `kind=PROFESSIONAL` 与 reason，仍必须与用户授予的参数完全相等；快照固定全部问题 ID、source、requestVersion、answerRevision 和当前政策版本。A19 只保存原答，不授予工具、预算或推进。

工作暂停是 execution_policy.paused，允许保存事实。委托禁用、撤销、authority_target 暂停、人类接管、限制或变化的世代仍会拒绝秘书动作。原 outbox、原 UUID 和回执用于对账；UNKNOWN 外部结果不自动重放。

<a id="formal-questions-telegram"></a>
#### Telegram

默认关闭。显式设置 `aiwde.questions.telegram.enabled=true`，使用现有 `aiwde.approval.telegram.token` 和 api-base 配置；不自动采用旧审批的默认 chat/allowed users。控制台当前 owner 明确绑定 user ID 与正数 private-chat ID，重新绑定/解绑递增世代，使旧关联和排队送达失效。

控制台逐问题明确选择发送。outbox READY→SENDING→DELIVERED，未知外部结果或重启遗留 SENDING 为 UNKNOWN，不自动重发。token 15 分钟有效，服务端仅保存摘要。文本必须回复已登记且当前有效的送达 messageId；按钮匹配 token、问题版本、绑定世代、用户及私聊。群聊、无关联文本、错用户、旧 token 均不能回答或授权。超出单消息大小的问题保留控制台显示并将送达 INVALIDATED，不截断授权范围。

启用旧审批时复用同一 poller，否则使用问题 poller。先持久保存最小收件，再提交 offset；消费者独立去重。新问题前缀不会落到旧审批。使用本机文件锁拒绝同一 bot 重复启动；多主机部署必须保证仅一个实例持有该 bot。本期没有跨主机接管协议。

<a id="formal-questions-控制与授权申请"></a>
#### 控制与授权申请

暂停阻止新领取和推进，在途按已有授权收尾。取消撤销新准入，提交精确停止请求；运行中和 YIELDING 项目保留至真实确认，未知结果由有权限的人类核对。不会调用旧取消服务的 Git 回滚，不自动重试工具或模型。

授权问题固定 requestId、维度、loopId、amount、cumulativeCeiling。控制台人类须具备当前审批角色；Telegram 复验绑定 owner 对应当前角色，必须点击具体申请按钮。秘书必须具有真实有效的 A18_BUDGET 固定授权，并与本申请所有范围及 UUID 匹配，才能提交 APPROVE。ledger 的同一 decisionId 防止多渠道重复追加。A19、普通文本或“可以”不能单独增加额度。

初始执行加最多三次回跳仍由执行账本统一计数。

<a id="formal-questions-证据范围"></a>
#### 证据范围

本次只进行静态调用链检查和适用的离线编译/语法编译，不启动服务、Worker、模型或 Telegram，不连接数据库。实际发送、并发回答、进程中断、跨 Worker 取回和原生协议行为尚无运行证据。首期存储局限和单 bot 实例前置是部署合同，不是运行验证通过声明。

<a id="recovery"></a>
## 4. 排障与恢复

先定位员工、任务和尝试编号。处理中断时，用原执行位置与证据确认实际结果，再决定采用已有结果还是重试。

<a id="operations"></a>
### 员工运维


<a id="operations-启动与日常检查"></a>
#### 启动与日常检查

1. 由控制平面托管时，按 [Python 员工部署](../README.md#install)准备解释器和依赖，然后在 [Agent 工厂](#agent-factory)配置模型、运行时及自动启动。独立或自定义员工按[接入指南](#worker-development)设置控制平面地址、员工标识和机器凭据。
2. 在 Web Console 的「员工」页按员工标识核对注册、状态和最近心跳。员工已注册但未领取时，按[任务准备](#execution-configuration)核对任务所需能力、模型配置、受控工具及执行条件。
3. 手动实例的启动参数以对应实现的说明和[环境变量参考](#environment)为准。检查工厂托管进程时，在控制平面主机上查看部署位置和进程配置。

[Python 员工维护与迁移](../README.md#五维护与迁移)列出连接、Codex 路径和取消后仍被占用等常见问题。[受控执行](#execution-guard)说明执行政策、凭据与计量边界。

<a id="operations-中断与恢复"></a>
<a id="workbench-中断后核对"></a>
#### 中断后核对与恢复

统一任务或工作流的执行租约到期后，平台显示「执行中断，结果待核对」。原租约和执行容量会保留，等待核对结果和进程收尾。

1. 在[员工工作台](#workbench)找到原任务和尝试编号。核对已执行操作、停止回执和已有输出。执行目录和交接材料可按 [Plan 位置与交接](#plan-locations)定位。
2. 在员工所在设备查找尝试证据。用 `owner.json` 对照任务与尝试，用 `events.jsonl` 核对操作。目录取决于实例的[环境配置](#environment)。
3. 按[人工核对流程](#execution-guard)记录未知操作的实际结果。确认原进程及工具已停止后，再提交停止确认。
4. 如已收到正式成功结果，选「使用已记录的结果」继续后续步骤。确认原执行结束后，也可选「重试本步骤」启动新执行。评审按工作流明确配置的步骤安排。

<a id="operations-更新员工"></a>
#### 更新员工

1. 更新前让旧实例停止领取，并核对在途尝试及未确认的发布或工具操作。保留所需配置、版本记录与执行证据。
2. 按对应实现的部署说明更新源码或安装目录及运行环境，重新检查注册、领取与交付。涉及协议或配置版本时，核对[公共执行契约](#runtime-contract)和对应版本的 FD。

<a id="quality-comparison"></a>
### 员工质量对照


运行 `python scripts/worker-quality.py` 可复查三类平台行为。使用本机 Python、JDK 和 Maven 离线依赖。需要指定 Maven 缓存或离线设置时，加 `--maven-repository` 和 `--maven-settings`。脚本只运行表中的固定用例，输出 JSON。`localCheckMs` 包含本机测试进程开销。模型调用、Token、费用和领取等待留空。

| 场景 | 固定输入 | 判定 |
|---|---|---|
| 文字开工 | 持有共享目录锁的 Git 样例、已有报告、一个通用文字任务 | 可开始准备，读取前序报告，交接继续指向原项目。 |
| 文件交付 | 临时文件需要两处修改，任务要求执行两项检查 | 修改一次落盘。检查前的旧回执、非零退出和后续改动都无法充抵必需检查。 |
| 中断重试 | 一个过期的实际运行记录和明确的停止确认 | 原尝试仍可查看，人工重试只重新开放当前任务的领取机会。 |

<a id="quality-comparison-实际任务对照"></a>
#### 实际任务对照

每一组使用相同任务、相同源文件版本、模型和推理强度、工具规则及必需检查。改动一项后再跑另一组。文字用例可使用一段固定资料，核对答案中的三个事实及其引用。文件用例使用同一新闻样例，核对默认日文、显式简体中文与 JSON 结构。中断用例应使用隔离的执行，确认 Worker 停止后手动重试。

每组记录任务和尝试编号、是否满足验收、是否返工、领取等待、第一次模型调用前准备、模型调用数、已知 Token、估算费用及缺失记录。把平台准备或恢复失败、模型未按要求执行和交付检查失败分开写。验收以产物及正式回执为准。真实模型结果不用于替代平台定向用例。

<a id="protocol-and-settings"></a>
## 5. 协议与配置

本章供部署、实现和联调时查阅。平台侧接口、能力名称和交付格式见[员工协议](https://github.com/bruceasu/aiw-de/blob/develop/docs/current-zh/CONTROL-PLANE-API.md#worker-protocol-v1)、[能力与分配](https://github.com/bruceasu/aiw-de/blob/develop/docs/current-zh/WORKER-CAPABILITIES.md)与[任务输出](https://github.com/bruceasu/aiw-de/blob/develop/docs/current-zh/TASKS-AND-WORKFLOWS.md#task-outputs)。

<a id="plan-locations"></a>
### Plan 执行位置与 Worker 交接


FD-074 采用全新执行契约，不兼容旧 Worker 的 Workspace assignment 和文件上传交接流程。部署时需同时更新平台与维护中的 Python、TypeScript、Go Worker。

<a id="plan-locations-执行位置"></a>
#### 执行位置

`WorkflowPlanSpec.location` 可省略。声明时平台仅记录并传递字符串，不检查目录存在、内容、链接或 Git。Worker 负责创建或解析位置；所有 Worker 必须能访问同一个共享文件系统位置。显式相对路径的解释由 Worker 的部署目录约定，建议使用各 Worker 都可访问的绝对路径。

未声明时，平台在 `aiwde.plans.temporary-root`（默认 `data/plan-locations`）下创建 Plan 专用临时目录。确认或首次领取时固定位置，所有步骤、评审与重试复用它。平台只管理该临时目录的分配与最终清理，不准备仓库。

<a id="plan-locations-worker-执行策略"></a>
#### Worker 执行策略

- 单仓库根目录且具有可用提交时，通常创建位于 `.ai/worktrees/<plan-key>/<attempt-key>/` 的专用 detached worktree。它属于该 Plan，多个并发任务各有独立 worktree。
- 原目录有未提交内容、无可用提交、Git 不可用或无法安全创建 worktree 时，保留目录并串行执行；不丢弃原有改动以强行创建隔离。
- 包含多个仓库的目录、非 Git 目录直接执行；不逐仓库自动创建 worktree。
- 各语言通过真实目录下 `.ai/locks/execution.lock` 的原子目录创建协调跨进程访问。独立 worktree 各自持锁，共享原目录没有隔离时串行。陈旧锁不自动抢占，需先确认原执行停止后协调恢复。
- 不同目录的 Plan 可直接并发。独立讨论/规划分析使用每个 attempt 的空沙箱，不接入业务目录内容。
- 受控执行仍遵循工具授权、预算、租约、只读策略和停止确认。任务正文不会自动授予网络、命令或 Git 权限。

Worker 根据任务内容处理 clone、checkout、初始化项目等工作。平台不生成 branchName，不固定 Git HEAD，不自动合并或 reset。

<a id="plan-locations-固定交接契约"></a>
#### 固定交接契约

领取响应提供 `planId`、`location`、`handoffProtocol: aiw.handoff.v1`。上游输入包含生产者 `taskId`、`attemptId`、报告摘要和可选的 `handoff` 引用。

Worker 在模型及其执行资源停止后，写入共享位置：

```text
.ai/handoffs/<SHA256(taskId)>/<SHA256(attemptId)>/
  report.md
  manifest.json
```

manifest 至少包含 `protocol`、`taskId`、`attemptId`、`planId`、`workingDirectory`、`completedAt`、`report`、`reportSha256`、`verdict`。`gitResult` 可为空；可扩展声明产物引用。报告以 UTF-8 原始字节独占写入，接收方同时检查 manifest 与报告摘要。修改过的源文件不上传、不自动复制到交接目录。代码留在真实工作目录中。

Worker 完成请求包含：

```json
{
  "workerId": "worker-1",
  "leaseToken": "current-token",
  "report": { "verdict": "PASS", "summary": "Completed the requested work." },
  "gitResult": null,
  "handoff": {
    "manifest": ".ai/handoffs/<task-hash>/<attempt-hash>/manifest.json",
    "sha256": "<manifest-sha256>"
  }
}
```

平台检查租约、身份、路径格式及不可变汇报，在同一个完成事务中登记引用；不打开 manifest，不检验工作区内容，不将自报摘要视为评审通过。依赖任务固定生产者 attempt 的引用，接收 Worker 验证 manifest 摘要、来源和路径，再决定如何使用工作目录及产物。多个分支的结果需由相应 Worker 显式整合，不由平台推断合并。

<a id="plan-locations-保留与清理"></a>
#### 保留与清理

失败、重试、暂停及完成响应不明时保留现场。单个任务结束不删除 worktree 或 Plan 目录；进程终止不明时还要保留锁。用户目录不自动 reset、清空或删除。

取消先走停止与确认流程，平台不通过 Git 删除分支或回退文件。专用 worktree 仍由 Worker 管理，保留现场可供诊断或明确的清理任务使用。

Plan 正常完成或最终取消且执行已停止后，其 owner 可调用 `POST /api/r1/plan-editor/plans/{id}/location/cleanup` 清理平台拥有的临时目录。未确认停止的 attempt、未知状态、占用中的目录锁或未完成的其他位置引用会阻止清理。清理限定配置根目录下由平台分配的直接子目录，拒绝链接子树，先隔离目录再删除；不执行 Git 操作。

隔离目录为确定性的 `.cleanup-<SHA256(planId)>`，外部 `.owner` 标记保存所属 Plan 和原始位置；删除失败或事务回滚后，重试继续处理同一隔离目录，实际删除完成后才标记 cleaned。清理不是任务完成的自动副作用。

`.ai/` 交接文件随目录清理删除；数据库保留执行摘要及引用元数据，历史引用不保证清理后仍可读取。需要长期保留的产物由 Worker 按任务要求放到持久位置。

<a id="plan-locations-验证范围"></a>
#### 验证范围

FD 记录实际编译与独立静态审查证据。无真实 Worker、共享文件系统、进程中断、数据库迁移或模型执行证据时，不声称这些路径已通过运行验证。

<a id="runtime-contract"></a>
### 员工公共执行契约

> FD-074：执行位置与交接以 [Plan location 契约](#plan-locations)为准。领取响应提供 location，可写结果为 DELIVERY，Git 结果可为空。新执行协议不使用 Workspace assignment、平台固定基线或修改文件上传。


<a id="runtime-contract-fd-030-平台skill资源"></a>
#### FD-030 平台Skill资源

新增`aiw.skill.files.v1`/`skill-files-v1`：三语言SDK/API和AppServer按Claim固定文件集校验完整字节，入口/清单进入提示词，辅助文件通过`read_skill_file`按需读取。来源、版本、摘要、Task/Attempt不匹配须失败，不回退目录或新版本；资源不增加工具权限。独立目录保留，CLI不支持新平台资源任务。完整合同见[说明](#skill-files)。

<a id="runtime-contract-fd-016-统一执行契约"></a>
#### FD-016 统一执行契约

三语言九字段 Profile：name、workerIdPrefix、roleCapability、allowedTaskTypes、readOnly、instruction、protocolSkills、primarySkill、resultKind。allowedTaskTypes 只能为 [EXTERNAL_WORK]；DELIVERY 要求 readOnly=false，REPORT/VERDICT 要求 readOnly=true。不兼容旧任务或八字段配置。

| 启动角色 | TaskType | 注册能力 | primarySkill / skillRef | resultKind |
|---|---|---|---|---|
| goal-discussion | EXTERNAL_WORK | goal-discussion | goal-discussion | REPORT |
| requirements | EXTERNAL_WORK | requirement-analysis | software-requirements-analyst | REPORT |
| architect | EXTERNAL_WORK | solution-architecture | solution-architect | REPORT |
| planner | EXTERNAL_WORK | implementation-planning | implementation-planner | REPORT |
| coder | EXTERNAL_WORK | coding | coding-work-package-executor | DELIVERY |
| integrator | EXTERNAL_WORK | integration | coding-work-package-executor | DELIVERY |
| repairer | EXTERNAL_WORK | repair | coding-work-package-executor | DELIVERY |
| reviewer | EXTERNAL_WORK | code-review | software-code-reviewer | VERDICT |
| verifier | EXTERNAL_WORK | verification | software-test-verifier | VERDICT |
| integration-verifier | EXTERNAL_WORK | integration-verification | software-test-verifier | VERDICT |

skillRef 必须精确匹配启动角色的 primarySkill；技能在模型与工作区动作前从可信 skills 根读取冻结。verifier 与 integration-verifier 独立启动、单独能力；附加技术能力不能冒充其他执行角色。release-readiness/orchestrator 仍不可执行。

REPORT 返回非空 PASS summary；VERDICT 返回非空报告且末行 AIW_VERDICT: PASS/REPAIR_REQUIRED；DELIVERY 返回非空 PASS summary 和交接引用。实际产生 Git 结果时才提供 resultRevision 和 changedFiles，不要求固定 Git baseRevision。仓库和版本要求由任务内容表达，Worker 自行准备执行环境。只读角色不 stage/commit/push。

TypeScript 明确选择 codex-cli、codex-app-server 或 openai-agents；两 Codex 模式使用系统已安装 CLI，不限制精确版本，无 SDK/CLI/平台包依赖，无下载或自动回退。Exec 为独立 attempt 进程；App Server 是受管 stdio 服务，每 slot 独立 thread/turn。Go 保留 codex-cli/codex-app-server/openai-api。

FD-020 将 Python 替换为 codex-app-server/openai-agents，删除 codex-sdk；Python 每 attempt 独立 App Server 进程与 ephemeral thread，正常及异常返回前核对进程组终态，不明时停止 slot并保留资源。详见 [员工参考实现](#worker-examples)。

<a id="runtime-contract-共同-goal-discussion-角色"></a>
##### 共同 goal-discussion 角色

各员工包独立维护目标讨论的配置与技能。任务使用 `goal-discussion` 作为能力和技能引用，结果为纯文本 `REPORT`。Java 仅接纳有效的终态结果及 1–16000 字符的报告，建议不会成为修改或批准。目标讨论使用冻结资料和每次执行的独立空目录，拒绝工作区分配。API 模型不使用工作区、命令行或 AIW 工具，Codex 保持只读且禁用网络。

Java `openai` backend允许openai-agents/openai-api，`codex` backend允许codex-cli/codex-app-server；无语言白名单，仍受各包实际实现、角色能力及冻结批准profile约束。Python配置codex-sdk明确拒绝，不替旧冻结任务自动改profile或提供方。新增/删除支持必须同时更新本契约、规范资产、包内副本及主矩阵。

操作授权与资源协调分别处理。只读 API 无写入/host shell；Codex 内部 shell 受原生 sandbox 和主机政策约束。任务、Skill、报告不能提升 shell、网络、测试、发布权限。计划须经理确认；preferredSkills 仅排序；报告不形成第二工作流或自动修复。

<a id="runtime-contract-单次-attempt"></a>
#### 单次 attempt

1. 校验角色、任务类型和模型指导，调用 start，维持独占租约。
2. 准备工作区、固定输入版本与 Skill 来源，建立整体期限和执行元数据。
3. 执行有界模型与工具，记录调用关联、完整性、取消及副作用。
4. 等待活动工具结束，校验报告及只读工作区，准备结果并按政策发布。
5. 检查所有权并上报 complete。终态不确定时记录未知，由控制平面恢复。
6. 异常时停止新增副作用，等待活动操作终止，在仍拥有有效租约时按原契约上报 fail，然后进行有界清理。

准备、模型、工具、报告和 Git 发布共享整体期限；清理使用单独期限。drain 停止领取并完成在途工作，不等同于中断。取消不等于撤销已经发生的文件或远端修改。

<a id="runtime-contract-控制平面源码基线"></a>
##### 控制平面源码基线

TaskExecutionService 的 complete/fail 要求 RUNNING 且租约未过期、属于调用 Worker；complete 的任务更新使用 completeOwned，失败使用 failOwned。现有 complete/fail 不提供已完成请求再次返回成功的幂等接口。响应丢失属于结果未知，Worker 不自行重跑整个任务。

现有 failureCategory 仅有 UNKNOWN、RATE_LIMIT、MODEL_ERROR、OUTPUT_INVALID、TOOL_ERROR、CONFIGURATION。内部取消、权限、证据和资源错误映射到这些值，不新增公开枚举。TS RuntimeFault 的 TIMEOUT 只用于内部取消与工具终态，向控制平面上报时映射为 TOOL_ERROR。

代码任务保持 WorkspaceResult 的 resultRevision、changedFiles、publicationRef。审查/验证必须给出 report；所有 DELIVERY/REPORT 角色必须给出非空 PASS report。发布与报告校验必须遵循这一既有契约。

<a id="runtime-contract-并行与工具结果"></a>
#### 并行与工具结果

- 独立读取和不同文件操作有界并行，同一文件的读改写全过程排队。
- shell 无可靠文件声明时，与工作区写入协调；Git 收尾必须等待活动工具结束。
- 队列等待可以取消；已经执行的 I/O 没有终止前不释放资源。普通已结束的失败不阻塞后续操作；子进程或 I/O 终止未确认时保留租约，拒绝该协调器的后续操作，主机停止领取并保留工作区待人工对账。
- 路径策略拒绝工作区外路径、Git 内部路径、符号链接及危险硬链接写入；路径检查不等于操作系统沙箱。
- 工具调用与结果按 ID 关联，完成顺序可以不同。嵌套调用经过同一授权、取消与输出边界。
- 参数或响应长度截断造成的调用不完整必须拒绝执行，不因为剩余 JSON 能解析就认为完整。
- UTF-8 行/字节上限包含提示标记。完整结构返回或明确拒绝；搜索部分完成、截断和结果未知分别标记。
- 多区域编辑在原始内容上校验唯一匹配和重叠，再一次写入；格式保留，冲突不产生部分计划修改。

<a id="runtime-contract-上下文与证据"></a>
#### 上下文与证据

任务约束、角色规则、验收和来源引用必须显式保留。初始输入及历史都设预算；精确 usage、估算与未知区分。预算不足时明确失败，不悄悄删除必需冻结材料。

历史压缩可关闭；启用前核实 SDK 合法历史、模型窗口和预算。摘要是派生材料，不成为人工批准；不拆散工具调用与结果，保留最近细节和可回查来源。

G1：首期接受取消或租约丢失竞争窗口内可能已完成的远端发布，必须记录与对账。发布结果无法确认时标记未知，不承诺自动回滚。

G2：必存执行元数据，访问沿用主机文件权限。新增 attempt 日志保存 30 天，在 Git 工作区外，容量有界；关键证据保存失败不回报成功。用户已明确 G2 覆盖全部 Worker 会话，包括 SDK/CLI 自身及派生线程；完整提示词、源码和会话正文不能因来自既有 SDK 而落盘。既有明确业务 report 和 FD 工件沿用其字段及保留契约，不能增添完整聊天转储。

执行日志保留输入版本、调用关联、终态、取消、发布和结果校验等元数据。密钥和租约令牌不进入常规日志或插件环境。字段和拒绝规则见 [公共输入契约](https://github.com/bruceasu/aiw-de/blob/develop/workers/demo-workers/demo-worker-typescript/runtime-core/PUBLIC_CONTRACT.md)。

生产禁存涉及员工、CLI、工具子进程及部署环境的实际证据。验证项目见[部署限制](https://github.com/bruceasu/aiw-de/blob/develop/docs/current-zh/DEPLOYMENT-AND-OPERATIONS.md#上线核验)。

<a id="runtime-contract-运行时能力基线"></a>
#### 运行时能力

平台托管员工使用 [Python 流程实现](../README.md#codex-app-server-migration)。独立接入可参考 [Go](https://github.com/bruceasu/aiw-de/blob/develop/workers/demo-workers/demo-worker-go/README.md)和 [TypeScript](https://github.com/bruceasu/aiw-de/blob/develop/workers/demo-workers/demo-worker-typescript/README.md) 示例的运行时说明。不可观察的行为记录为 unknown 或 unsupported。

<a id="runtime-contract-输入与拒绝样例"></a>
#### 输入与拒绝样例

见下列拒绝条件和各版本协议说明。旧类型、缺失/越界 skillRef、错误角色能力、缺失必需 workspace、审查 revision 不匹配、空报告或无效末行均拒绝，不调用模型或产生工作区业务修改。计划提议和单步分析不自动补齐流水线，REPAIR_REQUIRED 不自动派生任务。

<a id="runtime-contract-optional-step-ai-preferences"></a>
#### Plan 步骤的模型偏好

Claim 可返回 `aiPreferences: { model: string | null, effort: string | null }`。已确认的步骤偏好供该步骤的执行和评审共用。偏好缺失或无效时采用员工配置，控制平面批准的 Profile 政策继续适用。

模型或强度遭明确拒绝、且尚未运行任何工具时，员工可以用自身配置回退一次。一般代码失败、工具已经执行或回退已经失败时，直接按原任务规则记录结果。

实际参数和回退原因记入本地尝试证据。旧员工可忽略该可选字段。配置和运行时限制见[员工环境变量](#environment)。

<a id="runtime-contract-versioned-per-task-configuration"></a>
#### Versioned per-task configuration

Python Workers may advertise `execution-config-v1` only with the verified execution guard adapter.

The optional `executionConfiguration` claim payload contains an immutable reference, its exact UTF-8 JSON content and the selected Worker capability snapshot. New tasks require this version; unsupported Workers cannot claim them.

Existing launch-role tasks keep their contracts.

Preparation validates registered Skills/knowledge, output format, exact approved AI profile, backend/resource capability and confirmed permissions/budgets before atomically materializing a claimable task.

Each Attempt rechecks the snapshot and constructs a new Agent context. Knowledge remains explicitly scoped; a category, method or Skill never grants permission. Prepared AI parameters do not use legacy Step preference fallback.

OpenAI Agents and Codex App Server consume the same guarded tools. The Python App Server transport now implements Windows Job Object ownership as well as Unix/WSL process groups;

actual Windows and CLI behavior still requires runtime evidence. The personal secretary reuses these Runtime implementations in model-only mode, without Worker tools, registration or leases;

it retains its own private context and action authorization. Versions are recorded as evidence, not allowlisted. Cancellation and UNKNOWN retain the execution guard semantics across configuration switches.

See [configuration contract](#execution-configuration), [guard contract](#execution-guard) and [secretary setup](../../personal-secretary/README.md). Current FD evidence governs verification; this section is not a runtime certification.

<a id="execution-guard"></a>
### 受控执行部署与人工核对


FD-029 的接口版本为 `aiw.execution.guard.v1`。这是源码实现及部署约束说明；离线编译不证明真实沙箱、并发或恢复已通过。默认工作流没有执行测试、模型、数据库迁移或真实项目命令。

<a id="execution-guard-当前计量模式fd-032"></a>
#### 当前计量模式（FD-032）

默认 `AIW_EXECUTION_ACCOUNTING_MODE=record-only`（对应 `aiwde.execution.accounting-mode`）：动作累计次数、任务数、Attempt 时间/用量/费用、预留、回跳和未知项继续记录，但预算缺省、额度用完、超额、未知计量不阻止准备、领取或推进。审计和人工核对入口保留，历史记录无需先核对才能启动无关新工作；不会自动产生阻塞执行的预算追加问题。授权页显示实际模式，预算追加表单在仅记录时不显示。

政策可省略 `budget`，或只填写已知的非负参考数据；单次预留可以为零。缺价格时已启动 Attempt 的费用记录为未知/null，保留实际 token 和时间；确认从未启动的 Attempt 记录已知零执行费用。按冻结原政策的价格结算，不用后来价格重算历史。

需要恢复预算限制时，部署方显式设置 `AIW_EXECUTION_ACCOUNTING_MODE=enforce` 并重启平台。此模式要求完整限额、定价与正的单次预留，恢复下面所述的余额、未知计量、原/当前价格兼容及回跳预算检查，且不清空历史计数或改写费用。其它值拒绝启动。切回严格模式前应核对现有缺省配置与未知记录；它们可能重新使新工作等待。仅记录模式本身不设累计成本上限。

两种模式都继续检查身份、工具范围、固定输入、命令沙箱、暂停与撤销和员工并发容量。未确认的外部操作需人工核对，原任务、尝试和租约继续占用资源。

<a id="execution-guard-启用顺序"></a>
#### 启用顺序


1. 配置人类控制台认证及 `AIW_WORKER_TOKEN`。没有共享机器凭证不能确认执行政策；浏览器 Cookie 不能代替任务的 Worker/Attempt/Lease。

   Windows 本机可运行 `./scripts/configure-local-worker-token.ps1`，在仓库根目录的私有 `.env` 中补充缺省共享令牌。脚本保留已有非空值，输出会省略凭证，并拒绝写入已受 Git 跟踪的 `.env`。

   平台的 `scripts/startup.bat` 和 `scripts/startup.sh` 读取这份文件。专业员工启动时应加载同一个 `AIW_WORKER_TOKEN`。保存配置后重启平台。

   秘书的个人身份凭证与此令牌用途不同，不能互相替代。网页准备文件范围时会提前检查此项，避免完成计划确认后才因平台缺项回滚。
2. Python Worker 使用 `AIW_EXECUTION_GUARD=true`。启动时读取本地 Profile/Skill，按摘要声明 `fixed-profile:`、`fixed-skill:` 能力。执行前重新校验实际 Skill。旧 Go/TypeScript 不声明本协议能力。
3. 通过 `/ui/authority` 确认执行范围和固定输入。默认仅记录，预算可选；严格模式还需确认预算。每个新受控业务任务在创建事务中记录一次 TASKS；技术 Attempt 不增加 TASKS。以前尚未执行的任务首次绑定时补记，重复绑定不重复消耗。
5. 准备输入、工具、后端或命令能力有缺口时不领取。FD-027 负责新增动态配置/知识的准备，FD-028 负责正式问题和续行绑定，FD-026 负责图及循环转移；它们消费本协议，不复制账本。

<a id="execution-guard-政策与固定依据"></a>
#### 政策与固定依据

政策 JSON 字段对应 `GuardContract.Policy`，包含以下内容：

| 字段 | 含义 |
| --- | --- |
| protocol | 固定为 `aiw.execution.guard.v1` |
| ownerId、planId、revision、expiresAt | 当前人类 Owner、精确计划、从 1 递增的版本、到期毫秒时间 |
| rules | `tool`、`repositoryRef`、`pathPrefix` 的封闭列表；不填写就不授权 |
| commands | 有独立明确许可的命令配置，见下文；默认空列表 |
| budget | 可省略；包含 timeMs、tasks、costMicros、attemptTimeMs、attemptCostMicros、price，严格模式要求完整配置 |

工具枚举为 READ、SEARCH、WRITE、GIT、COMMAND、MODEL。资源是规范的仓库相对路径，根使用 `.`。实际范围是最初确认政策与当前有效政策的交集。命令还须保持最初配置与当前配置完全相同。政策版本变化不会扩大已固定任务的权限；撤销世代变化和到期阻止新操作。已提交 STARTED 意图的操作属于已授权在途，后续真实结果仍可报告。

严格模式下，timeMs、tasks、costMicros 或 price 未配置时，等待用户配置再自动执行；attemptTimeMs 和 attemptCostMicros 要求正整数预留。仅记录时上述预算字段不作为运行门槛。预留不代表硬上限。price 明确 unit、revision、inputPerMillion、cachedPerMillion、outputPerMillion，费率单位为每百万 token 的费用微单位。费用是应用估算，不是服务商账单。

固定输入 JSON 对应 `GuardContract.Bind`：planId、policyRevision、sourceDecisionId、configurationDigest、references。references 的每项包含 kind、id、revision、sha256；同 kind/id 不能重复。

固定 Profile 路径使用 `kind=skill`，ID 为技能包名，摘要按员工的 `skill_package` UTF-8 文本计算。`configurationDigest` 是 `ProcessProfile` dataclass 字段按键排序、紧凑 JSON 编码后的 SHA-256。员工须声明匹配摘要才能领取。

报告、代码和真实上游尝试来自固定 `TaskInput`。FD-027 扩展了动态配置和知识的准备与校验。

任务和政策指向相同 Plan，必须具有固定的完整 Git 基线和 `execution-guard-v1` 能力。输入固定后不能原地改写 instruction；补充输入建立续行任务。声明分类、Profile、Skill 或知识不会产生工具权限。

<a id="execution-guard-双后端和版本兼容"></a>
#### 双后端和版本兼容

OpenAI Agents 只注册 broker FunctionTool，不暴露任意 shell、网络、安装或部署工具。依赖不锁版本，按所需 API 判定兼容，记录实际安装版本。没有接口时修改适配层，不自动安装或更新包。

Codex App Server 的模型路径要求 Unix/WSL，以及操作者预先准备、位于项目之外的 `AIW_CODEX_GUARD_HOME`。不能使用当前个人 Codex home，不复制其登录凭证。模型的 cwd 是空目录，项目文件只通过 dynamicTools 访问。

专用 home 的 config.toml 必须使用命名 Profile（默认 `aiw-model`），根目录 deny、`:minimal` read、网络关闭，不授予任何项目根或额外文件权限。禁止旧 sandbox 设置、MCP、项目层、私人指令、插件、hooks 和外部环境。干净 home 中不能有额外的 Skill/插件/指令来源。

启动前导出本地协议 schema，检查 dynamicTools、item/tool/call、用量、命名权限及 command/exec 的必需字段；不使用 CLI 版本白名单。配置来源必须可核对。模型路径通过 `experimentalFeature/list` 核验全部有效功能均关闭，并在创建线程后再次核验；配置含未知 flag、缺少必须状态、分页不完整、存在生效原生功能或无法确认 activePermissionProfile 时拒绝。

额外功能默认开启的新版本会报兼容缺口，不能静默忽略。

此严格预检可能拒绝带有默认配置、管理层或自动附加能力的安装。应根据真实协议/配置证据修改适配层并重新审查边界，不能绕过检查。参考 [App Server](https://learn.chatgpt.com/docs/app-server)、[权限](https://learn.chatgpt.com/docs/permissions) 和 [配置参考](https://learn.chatgpt.com/docs/config-file/config-reference)。

<a id="execution-guard-文件及本地-git"></a>
#### 文件及本地 Git

文件操作拒绝绝对路径、上级路径、链接、重解析点、硬链接和受保护元数据，限制读写大小。write 需要前次读取的 SHA-256；新文件使用 ABSENT。目录通过 ls 显式探索，grep 只搜索一个文件。同一工作区的工具和命令串行执行。

Git 使用最小环境，禁用 hooks、fsmonitor、签名、pager、自动维护、外部 diff/textconv；拒绝执行型 filters、includes、merge drivers 等配置，每次操作复核配置摘要。工作区不 fetch、不 push。git_integrate 只能合并固定 TaskInput 中相同仓库的真实结果提交；冲突作为实际结果返回，须解决后提交。正式交付绑定真实结果版本及改变文件。成功工作区和本地结果分支作为证据保留，不在自动收尾中删除。

<a id="execution-guard-验证命令与进程收尾"></a>
#### 验证命令与进程收尾

Windows 命令适配器只为本机 Worker 上明确声明 COMMAND 的任务启用。每次命令使用一次性 `CODEX_HOME`，并显式启用 Codex 的 `[windows] sandbox = "unelevated"`；命名权限配置只允许工作区写入及必要工具链读取，关闭网络并拒绝读取受保护目录。Codex App Server 使用 Windows Restricted Token 执行命令。权限配置或沙箱无法确认时，命令失败关闭，不回退到无沙箱执行。

Windows Job Object 负责超时或取消时终止整个进程树，并执行配置的内存和进程数上限。PowerShell 固定为系统 Windows PowerShell，不加载 Profile、不接受交互；每个 PowerShell 命令都经过人工审批。Python 命令固定使用当前 Worker 解释器。Codex App Server 是隔离执行器，不是模型 Runtime；平台不会安装它，未安装时请连接已配置的外部 Worker。

Windows 命令输出有 App Server 固定 1 MiB 上限，Worker 另检查任务配置的上限。Linux/WSL 仍需显式设置 `AIW_GUARD_COMMAND_ENABLED=true`、宿主已委托的 `AIW_COMMAND_CGROUP_ROOT` 和 JSON 数组 `AIW_COMMAND_TOOLCHAIN_ROOTS`；宿主还须事先启用 cgroup v2 cpu、memory、pids 控制器。整个流程不提权。

每个命令配置明确 id、argv 数组、仓库相对 cwd、permissionProfile、timeoutMs、outputBytes、memoryBytes、processLimit。平台不接受模型提供的任意命令字符串。工具链只读根来自部署配置，不能是宿主根、用户目录或宽泛私库。

Linux/WSL 命令使用独立的无凭证 App Server `command/exec`，不调用模型或查询账户。可信 launcher 先进入操作专属 cgroup，再 exec App Server；后代继承该组。生成的命名 Profile 仅允许精确工作区和必要工具链，禁止网络、受保护元数据、命令 home 及宿主 socket/cgroup 入口。命令环境不继承模型或平台凭证。

Linux/WSL 命令正常返回、取消和失败后均执行 `cgroup.kill`，并确认 `cgroup.events` 的 `populated=0`。Windows 由 Job Object 终止命令进程树并确认活动进程数为零。清理失败或结果不确定时保留 UNKNOWN、工作区和槽，不伪报停止。系统权限、Profile 或进程约束不能确认时不声明命令能力。

<a id="execution-guard-阈值暂停追加与-unknown"></a>
#### 阈值、暂停、追加与 UNKNOWN

暂停会阻止新派发和推进；预算到限仅在严格模式阻止新工作。在途按当前有效权限收尾，消耗真实结算；并行时间相加，失败也计入。完成事实与推进分开持久化，暂停中的成果不丢失。配置恢复或追加后应用待推进事实，不重新执行原任务。

领取事务在同一目标准入锁内为精确 Attempt 预留时间和费用，与 Lease/Attempt 一并提交；严格模式不领取预留不足的任务；仅记录模式继续保留预留数据但不据此拒绝。已提交的 claim 属于在途，后来的暂停、预算到限或其他任务预留不会阻止它开始。start 仍复验 Lease、撤权/到期、固定依据和未知效果，实际执行计时从 start 开始。未启动的领取到取消/失联确认前继续占用资源与预留；确认结束后实际执行时间和模型费用为零。

已经启动但无法确定真实消耗的执行仍保留 UNKNOWN 和预留。

回跳账本按 Plan+loopId，初始执行另计；严格模式默认最多回跳三次，仅记录模式不按此额度阻止回跳。每个业务转移 ID 幂等消耗一次；追加不清零。人类明确追加目标、维度、loopId（仅回跳）、增加量和累计上限。秘书须有 A18_BUDGET 的当前有限委托、审批角色及对应固定参数，使用现有身份、世代、禁止和回执体系；私人 policy 不上传。

开始意图提交后丢失响应或结果时，只查询原 operationId。不能改 ID 重做。过期受控 Lease 不按旧恢复路径回队，未确认进程和工具结束前不释放资源。工具效果未知由当前 Owner/审批人核验，秘书只转交证据。执行时间或费用不能确定时保留相应预留及 UNKNOWN，不把人工等待当作已知执行时长。

控制台依次支持：核对每个未知效果 → 核验全部进程静止并确认停止 → 按证据核对未知计量维度。已知消耗不可重写。核对结果、停止确认和追加都有固定身份/摘要冲突检查，不自动退款、重放或回滚。

安全挂起先进入 YIELDING 并保留 Lease/槽；所有工具及执行静止后 ack 才进入 WAITING_INPUT、终结 Attempt 为 YIELDED 并释放槽。继续操作在正式回答 APPLIED 事务中建立唯一后继，将原任务置为非成功终态 CONTINUED；依赖和输入通过同一 lineage 解析最终真实成果。问题及计划/图有效绑定由其拥有者在该事务完成，不在本模块复制问题或图状态。

<a id="environment"></a>
### 员工环境变量


平台Skill文件集合同见[说明](#skill-files)。`AIW_PROCESS_SKILLS_ROOT`保留为独立部署本地资源入口；平台固定引用优先且不回退本地同名文件。新能力`skill-files-v1`由适配器自动声明，禁止通过环境变量伪装。Codex CLI不宣告此能力。

部署平台托管员工或独立 Python 员工，先看 [Python 员工说明](../README.md#codex-app-server-migration)。本页先列通用和 TypeScript 示例配置，[Go 与 Python 的差异](#environment-go--python-的差异)集中在后面。变量在 Worker 进程启动时读取，修改后会在对应进程下次启动时生效。

Python 使用 `codex-app-server` 或 `openai-agents`，旧 `codex-sdk` 配置按部署说明迁移。两类任务的配置入口见 [Python 工作区权限](../README.md#工作区权限)。

<a id="environment-设置方法"></a>
#### 设置方法

TypeScript Worker 的完整起点见 [worker.env.example](https://github.com/bruceasu/aiw-de/blob/develop/workers/demo-workers/demo-worker-typescript/worker.env.example)。
复制到自己的配置目录，修改后用 Node 的 `--env-file` 加载（需要支持该参数的 Node 版本）：

```sh
cd workers/demo-workers/demo-worker-typescript
node --env-file=/absolute/path/worker.env dist/index.js
```

这条命令需要事先生成 `dist/`。员工通过命令行指定的环境文件读取配置。
已导出的进程环境变量优先于 Node `--env-file` 中的同名值。凭据文件应放在仓库外，限制文件读取权限。
Go/Python 可通过 shell、服务管理器或容器注入环境；它们的入口不自动读取本示例文件。

<a id="environment-step-的模型与强度"></a>
#### Step 的模型与强度

Plan 编辑页的每个 Step 可以独立填写 `model`、`effort`，两项都可留空。
它们保存在 Plan 的 JSON 规格中，不需要新增数据库列；旧 Plan 没有这些字段时继续使用原有行为。
配置应用于该 Step 的执行、修复和独立评审，重新评审也会读取；不会应用于单独的恢复授权决策任务。

- 留空的字段由 Worker 自行选择，通常采用该运行时环境变量或 CLI/SDK 的默认值。
- 已配置 Control Plane `aiwde.ai` 模型策略时，优先匹配允许的配置；不匹配时回到 Worker 原有选择路径。Step 不扩大模型权限。
- 没有模型策略时，优先使用 Step 填写的字段；格式错误或运行时不支持的强度回退到 Worker 对应字段。
- 模型服务明确拒绝 Step 参数，并且尚未开始工具执行时，回退到 Worker 自身配置再尝试一次。回退也失败则正常报告失败，不循环尝试。
- 代码、工具、权限、网络错误不触发这类模型回退；已经执行工具的失败不会通过重新运行整项任务来回退模型。

TypeScript/Go 记录 `ai-settings` 和 `ai-settings-fallback` 本地 attempt evidence；Python 同名记录包含有效模型与强度。
Control Plane 的 start profile 记录初始选择；回退后的运行选择以本地 evidence 为准。

没有填写 Step 配置时，不额外增加参数失败重试。Python App Server 仅在创建 thread/turn 明确拒绝参数，或终态失败且没有 item 执行证据时允许沿用既有的一次参数回退；工具开始后不回退。

常用 Codex 强度：`none`、`minimal`、`low`、`medium`、`high`、`xhigh`；Agents/API 模式支持的范围更窄，
最终可用性取决于模型及运行时，拒绝时按上面的规则处理。模型名不固定在 UI 下拉列表，也不按 CLI 小版本限制 Worker 启动。

<a id="environment-通用连接任务场景与工作区"></a>
#### 通用连接、任务场景与工作区

下表默认值以 TypeScript Worker 为准。除特别说明外，时间单位为毫秒，数值预算须为正整数。

| 变量 | 默认值 | 用途 |
| --- | --- | --- |
| `AIW_AGENT_RUNTIME` | 必填 | `codex-app-server`、`openai-agents` |
| `AIW_CONTROL_PLANE_URL` | `http://127.0.0.1:8080` | Control Plane 地址 |
| `AIW_WORKER_ID` | `demo-ts-<运行时>-1` | 每个进程的标识应唯一 |
| `AIW_WORKER_TOKEN` | 空 | Worker Protocol Bearer token |
| `AIW_WORKER_MAX_CONCURRENCY` | `1` | 同一 Worker 的并发领取槽位 |
| `AIW_WORKER_CAPABILITIES` | 空 | 逗号分隔的技术能力，如 `typescript,node`；场景和仓库能力由 Worker 添加 |
| `AIW_REPOSITORY_REF` | 空 | 已注册的工作区引用；必须与 ROOT 一起设置 |
| `AIW_REPOSITORY_ROOT` | 空 | 对应本机工作区目录；必须与 REF 一起设置 |
| `AIW_WORKSPACE` | ROOT 或当前目录 | 无显式分配时的工作目录 |
| `AIW_WORKTREE_ROOT` | 工作区旁 `.aidev-worktrees` | Git 隔离工作树目录 |
| `AIW_PROCESS_SKILLS_ROOT` | 内置 skills 目录 | 可信任务技能所在根目录 |
| `AIW_WORKER_POLL_MS` | `1000` | 无任务时的轮询间隔 |
| `AIW_WORKER_HEARTBEAT_MS` | `20000` | Worker 与任务心跳间隔 |
| `AIW_WORKER_HTTP_TIMEOUT_MS` | `15000` | Control Plane 请求超时 |
| `AIW_GIT_PUBLISH_REMOTE` | 禁止设置 | 非空会拒绝启动，Worker 不执行 Git push |

`AIW_PROCESS_PROFILES_ROOT` 可指定 Go 和 TypeScript 的任务配置目录。两个示例在领取任务后根据技能引用及所需能力匹配配置。

<a id="environment-typescript-codex-运行时"></a>
#### TypeScript Codex 运行时

| 变量 | 默认值 | 用途 |
| --- | --- | --- |
| `AIW_CODEX_PATH` | 从 PATH 查找系统 CLI | 原生 Codex 可执行文件路径；不使用随 Worker 捆绑的版本 |
| `AIW_CODEX_MODEL` | 空，采用 CLI 自己的配置 | 未被 Step/模型策略选择覆盖时的模型 |
| `AIW_CODEX_REASONING_EFFORT` | `medium` | Worker 默认推理强度 |
| `AIW_CODEX_APPROVAL_POLICY` | `never` | 无人值守；其他值不被支持 |
| `AIW_CODEX_SANDBOX` | `danger-full-access` | 可选 `read-only`、`workspace-write`；选择 `workspace-write` 时只读任务仍使用 `read-only` |
| `AIW_CODEX_NETWORK_ACCESS` | `false` | 控制沙箱模式网络；danger-full-access 使用宿主网络 |
| `AIW_CODEX_MAX_OUTPUT_BYTES` | `4194304` | Codex 单帧和最终输出预算，字节 |
| `CODEX_HOME` | CLI 自身默认 | CLI 登录和配置目录；显式设置时必须在任务工作区之外 |
| `OPENAI_API_KEY` / `CODEX_API_KEY` | 空 | 可传递给 Codex 的 API 凭据；也可使用已有 CLI 登录 |

当前 TypeScript 原生 Windows Codex 模式受进程树终止确认能力限制，使用 Unix/WSL 或 Agents 模式。
这与 CLI 版本无关。

<a id="environment-typescript-openai-agents-运行时"></a>
#### TypeScript OpenAI Agents 运行时

| 变量 | 默认值 | 用途 |
| --- | --- | --- |
| `OPENAI_API_KEY` | 必填 | 模型 API 凭据 |
| `OPENAI_BASE_URL` | SDK 默认 | 可选 API 地址 |
| `AIW_OPENAI_MODEL` | `gpt-4.1` | Worker 默认模型 |
| `AIW_OPENAI_REASONING_EFFORT` | 空 | 不显式指定强度；非空支持 minimal/low/medium/high |
| `AIW_OPENAI_TIMEOUT_MS` | `120000` | 单次 API 请求超时 |
| `AIW_AGENT_MAX_TURNS` | `40` | 每次任务的 Agent 回合上限 |
| `AIW_AGENT_TOOL_TIMEOUT_MS` | `60000` | 单个工具执行超时 |
| `AIW_AGENT_MAX_OUTPUT_CHARS` | `24000` | 名称保留兼容，实际按 UTF-8 字节限制输出 |
| `AIW_AGENT_ALLOW_SHELL` | `false` | 当前宿主 shell 禁止启用 |
| `AIW_AGENT_AIW_TOOL_CATALOG` | 空 | 可选固定外部 aiw 工具目录文件，见 [示例](https://github.com/bruceasu/aiw-de/blob/develop/workers/demo-workers/demo-worker-typescript/aiw-tools.example.json) |
| `AIW_AGENT_COMPACT_HISTORY` | `false` | 是否压缩可见历史 |
| `AIW_AGENT_COMPACT_AFTER_BYTES` | 启用压缩时必填 | 压缩前输入字节阈值 |
| `AIW_AGENT_SUMMARY_MAX_TOKENS` | 启用压缩时必填 | 摘要 token 预算 |

运行入口强制关闭模型及工具数据日志和 tracing：`OPENAI_AGENTS_DONT_LOG_MODEL_DATA=1`、
`OPENAI_AGENTS_DONT_LOG_TOOL_DATA=1`、`OPENAI_AGENTS_DISABLE_TRACING=1`，并清空 `DEBUG`。
这些属于进程保护设置，不应依靠外部环境打开。

<a id="environment-typescript-时间预算证据与缓存"></a>
#### TypeScript 时间预算、证据与缓存

| 变量 | 默认值 | 用途 |
| --- | --- | --- |
| `AIW_WORKER_ATTEMPT_TIMEOUT_MS` | `900000` | 耗时提示阈值；不会取消执行；未设置时兼容 `AIW_AGENT_TASK_TIMEOUT_MS` |
| `AIW_WORKER_ATTEMPT_HARD_TIMEOUT_MS` | `0` | 硬取消期限，0 表示关闭 |
| `AIW_WORKER_CLEANUP_TIMEOUT_MS` | `10000` | 清理和确认资源终止的时间预算 |
| `AIW_WORKER_GIT_TIMEOUT_MS` | `120000` | Git 命令超时 |
| `AIW_WORKER_MAX_INPUT_BYTES` | `1048576` | 上下文输入预算 |
| `AIW_WORKER_EVIDENCE_MAX_BYTES` | `4194304` | 每次 attempt 本地证据预算 |
| `AIW_WORKER_EVIDENCE_ROOT` | 工作区旁 `.aiw-attempt-evidence` | 持久证据目录，必须位于任务工作区之外 |
| `AIW_WORKER_CACHE_ROOT` | `/mnt/temp/cache` | 按 Worker ID 隔离的缓存及临时文件根目录，必须为绝对路径 |

Worker 自动设置工具缓存变量：`TMPDIR`、`TMP`、`TEMP`、`XDG_CACHE_HOME`、`npm_config_cache`、
`NPM_CONFIG_CACHE`、`GOCACHE`、`GOMODCACHE`、`GOTMPDIR`、`PIP_CACHE_DIR`，并追加
`JAVA_TOOL_OPTIONS` 中的临时目录和 Maven 本地仓库参数。通常只设置 `AIW_WORKER_CACHE_ROOT`。

`AIW_TYPESCRIPT_COMPILER` 是内存语法编译脚本的可选模块路径，并非运行中的 Worker 配置。

<a id="environment-go--python-的差异"></a>
#### Go / Python 的差异

共用变量名不代表所有默认值和单位相同。下面列出与上表不同或只在对应入口使用的配置。
完整入口说明见 [Go README](https://github.com/bruceasu/aiw-de/blob/develop/workers/demo-workers/demo-worker-go/README.md)、[Python README](../README.md)。

| 项目 | Go | Python |
| --- | --- | --- |
| `AIW_AGENT_RUNTIME` | codex-app-server / openai-api | codex-app-server（默认）/ openai-agents |
| 任务配置 | 加载任务配置目录，按任务选择场景 | 直接运行 `process_worker.py`，按任务选择场景配置 |
| `AIW_PROCESS_INCLUDE_REFERENCES` | 默认 true | 技能包读取规则由入口决定 |
| `AIW_CODEX_REASONING_EFFORT` | high | high |
| `AIW_CODEX_SANDBOX` | 只读任务用 read-only，可写任务默认用 workspace-write | 普通任务默认 `danger-full-access`，可显式选择 `read-only` 或 `workspace-write` |
| Codex 审批 | `AIW_CODEX_APPROVAL_POLICY=never` | `AIW_CODEX_APPROVAL_MODE=deny-all` 或 `never` |
| Codex 网络 | 不允许启用 | `danger-full-access` 继承宿主网络，显式沙箱模式仍关闭网络 |
| 心跳/轮询/HTTP | 与上表相同的 `_MS` | `AIW_WORKER_HEARTBEAT_SECONDS=20`、`AIW_WORKER_POLL_SECONDS=1`、`AIW_WORKER_HTTP_TIMEOUT_SECONDS=15`，单位秒 |
| API 输出预算 | `AIW_AGENT_MAX_OUTPUT_BYTES=24000` | `AIW_AGENT_MAX_OUTPUT_CHARS=24000`，按字节 |
| API 默认模型 | gpt-4.1 | Agents runtime 默认 gpt-4.1 |

Go Codex 认证支持 `AIW_CODEX_AUTH_MODE=inherit` 和 `AIW_CODEX_AUTH_HOME`；细节见
[Go 员工说明](https://github.com/bruceasu/aiw-de/blob/develop/workers/demo-workers/demo-worker-go/README.md)。`AIW_CODEX_APP_SERVER_VERSION` 保留历史配置兼容，
不再是启动时的精确版本门槛。Python 已删除 Codex SDK，其 App Server 启动/迁移方式见 Python README。

Go/Python 的 `AIW_WORKER_ATTEMPT_TIMEOUT_MS`（默认 900000，兼容 `AIW_AGENT_TASK_TIMEOUT_MS`）仍是硬期限，并非上面 TypeScript 的耗时提示。
Go/Python 的时间预算和 evidence 实现独立于 TypeScript runtime-core；不要将 TypeScript 特有的缓存或历史压缩变量直接照搬。

Python 的 `AIW_WORKER_EVIDENCE_ROOT` 默认指向回退工作区父目录下的 `.aiw-attempt-evidence`。证据格式和目录校验见[员工运行时代码](../aiw_worker/worker/worker_runtime.py)。

<a id="environment-配置源码"></a>
#### 配置源码

- TypeScript：[入口](https://github.com/bruceasu/aiw-de/blob/develop/workers/demo-workers/demo-worker-typescript/src/index.ts)、[Codex](https://github.com/bruceasu/aiw-de/blob/develop/workers/demo-workers/demo-worker-typescript/src/codex-process.ts)、[Agents](https://github.com/bruceasu/aiw-de/blob/develop/workers/demo-workers/demo-worker-typescript/src/api-adapter.ts)、[时间预算](https://github.com/bruceasu/aiw-de/blob/develop/workers/demo-workers/demo-worker-typescript/runtime-core/settings.mjs)、[缓存](https://github.com/bruceasu/aiw-de/blob/develop/workers/demo-workers/demo-worker-typescript/runtime-core/cache.mjs)。
- Go：[入口](https://github.com/bruceasu/aiw-de/blob/develop/workers/demo-workers/demo-worker-go/main.go)。Python：[入口](../process_worker.py)、[API 运行时](../aiw_worker/models/openai_api_runtime.py)。
- Plan：[`WorkflowPlanSpec`](https://github.com/bruceasu/aiw-de/blob/develop/src/main/java/me/asu/aidev/workflow/domain/WorkflowPlanSpec.java)、[Step 配置协议](https://github.com/bruceasu/aiw-de/blob/develop/src/main/java/me/asu/aidev/workflow/application/WorkflowAiPreferences.java)。

<a id="skills-and-methods"></a>
## 6. 技能与工作方法

先按任务需要选方法，再查技能文件怎么固定和读取。组合角色的管理入口见[组合角色](https://github.com/bruceasu/aiw-de/blob/develop/docs/current-zh/WORKER-CAPABILITIES.md#composable-roles)。

<a id="optional-skills"></a>
### 为员工配置附加技能


在任务需要特定工作方法时，可为现有职责搭配技能。例如，为故障分析添加诊断方法，或用原型制作技能检验设计问题。

<a id="optional-skills-如何配置"></a>
#### 如何配置

除了为基础方法添加技能，也可[从空白或模板组合角色](https://github.com/bruceasu/aiw-de/blob/develop/docs/current-zh/WORKER-CAPABILITIES.md#composable-roles)，独立设置职责、技能步骤及整体交付。角色是组合模板，Worker仍是执行载体；下面原附加方法入口继续保留。

1. 在 `/ui/configurations` 的“自定义工作方法”选择仓库和适合当前任务的基础方法。
2. 从附加 Skill 列表选需要的技能，补充任务问题、范围和完成标准；预览并保存，再用于准备任务。可以按需与 [`prototype`](#optional-skills-原型制作) 组合。
3. 原有上限仍是最多六个附加 Skill。按任务选相关子集，不默认加载九项；基础方法自带的技能仍由原方法提供。
4. 主方法决定职责、是否可写以及 REPORT/VERDICT/WORKSPACE。附加技能补充工作方式，不能覆盖主职责或输出合同。若主方法无法承载请求，需按正常流程调整任务/基础方法，而不是靠附加技能换角色。
5. 读文件、写文档、Git、命令、预览或外部来源仍使用真实可用且获准的工具。选中研究或诊断不代表获得网络/测试工具；当前受控工具目录没有通用网页研究工具时，应使用提供材料或报告来源缺口。

例如：在架构任务中组合 `codebase-design`、`domain-modeling` 与 `research`，围绕正式需求和许可代码给设计建议；在获准修复任务中组合 `diagnosing-bugs`、按需要再添加冲突技能；文档任务可组合 `teach`、`edit-article`、`handoff`，产出仍按原主方法和文件范围交付。

<a id="optional-skills-技能与用途"></a>
#### 技能与用途

FD-040 将下列九项从已吸收的角色方法补成可单独勾选的完整 Skill。它们与 `prototype` 一样，组合给现有 AI Worker，不新增 Worker 类型、进程或主角色。用户写的 `diagnosing-bus` 按现有正确名称 `diagnosing-bugs` 接入，不建立错误拼写的别名。

| Skill | 适用问题与主要产出 | 权限与宿主差异 |
| --- | --- | --- |
| codebase-design | 具体模块职责、接口和测试边界；比较可用方案，给调用/错误示例及建议 | 设计方法不自动实施或另派设计代理 |
| improve-codebase-architecture | 结构摩擦、规则泄漏、跨模块改动；比较保持现状、局部改善及必要时的较大方案 | 聚焦指定范围，不默认全库扫描、重构或创建新计划 |
| domain-modeling | 术语、概念边界、所有权、状态和不变量；给正常/反例、提案及决策影响 | 观察到的代码不等于已确认业务规则；词汇/ADR写入需原文件范围 |
| diagnosing-bugs | 已报告故障或不明失败；形成症状、证据链、原因分类、假设及候选修正 | 静态诊断优先；实验、修复、测试及重试仍依原授权 |
| resolving-merge-conflicts | 真实在途冲突；按共同基线和双方意图修复允许的部分并交接剩余状态 | 不盲选整边、reset/abort或绕过Git适配器；不明时保留现场 |
| research | 有明确问题的资料/代码研究；有来源的结论、矛盾、适用范围与证据缺口 | 可用提供材料/获准仓库读取；不自动派研究代理、联网或发外部消息 |
| handoff | 中断、换人或继续任务；保留真实结果、原身份/修订、未知操作和下一步 | 简报不是新授权或派发事件；不猜Session或重复执行未确认操作 |
| teach | 在任务范围内讲解概念或做法；短学习单元、例子、练习/反馈及下一步 | 不自动创建课程目录、学习者画像或持久会话；未观察反馈不声称掌握 |
| edit-article | 修改给定文章/文档；调整信息顺序、结构、表述并交付修订与变化摘要 | 保留作者目的、事实/引用；不默认逐节审批、发布或扩写未经证实事实 |

FD-043 另追加 `delegation-planning`（委派判断）：按问题依赖、上下文、独立判断与合并条件，建议本地继续、隔离研究、独立审阅或并行。它可组合给现有角色，不直接创建任务、启动代理或更换模型。具体用法、证据交接与只读记录见[委派方法指南](#delegation-methods)。既有数量上限保持，新增资产不修改前十九个不可变资产。

<a id="optional-skills-方法与边界"></a>
#### 方法与边界

九个入口均包含实际步骤、所需输入、完成结果和缺口处理，正文为 Easy English，不引用宿主 `.agents/skills` 路径。来源是同名宿主技能及已吸收方法；适配时去除宿主自动代理、外部消息、FD命令、分支/交付、环境初始化和隐式持久状态。读取来源不等于执行九个宿主工作流。

诊断中的失败状态与原因分开，运行/修复预算按原任务保留。冲突修复只适用于真实在途操作：缺共同基线、双方意图或完成操作的受控适配器时，保留现场、说明缺口，不能绕开权限。研究引用实际读过的来源；教学练习和研究建议不是已执行结果。交接以正式输入和原操作结论为准，旧摘要不能覆盖它们。文章编辑返回修订正文或明确建议，文件保存、事实变更和发布仍按任务范围决定。

<a id="optional-skills-注册与验证"></a>
#### 注册与验证

平台规范源为 `src/main/resources/worker-skills/<skill>/SKILL.md`，各包进入 `index.files` 和公共资产目录；不改 `index.profiles` 或十一份主方法。九个新 `*-v1` 资产与既有十个资产独立，原 `prototype-v1` 保留。三语言对应副本同步，但不因此宣称新的动态配置后端支持。

原附加 Skill → 配置引用 → SkillFiles 完整文件冻结 → Worker 读取链保持。旧任务/配置不自动替换；新资产随正常平台更新供新配置选择。静态和离线编译不证明真实界面、装配实例、模型使用、诊断/冲突/研究/教学或编辑效果已经运行通过。

<a id="optional-skills-原型制作"></a>
#### 原型制作

`prototype` 是可选附加 Skill，不是 Worker 类型、主角色或新进程。既有编码/执行方法可以组合它，继续使用原来的 API 或 Codex 运行方式、代码基线、输出协议和权限。

<a id="optional-skills-配置步骤"></a>
##### 配置步骤

1. 打开 `/ui/configurations`，进入“自定义工作方法”，选择目标仓库和适合任务的基础方法。实际制作文件应选择可写方法，并具备当前仓库的写权限；只读方法不会因勾选 Skill 而变成可写。
2. 在附加 Skill 列表勾选 `prototype`，可补充本次原型要回答的问题、使用者、范围、完成标准以及希望比较的方案。预览并保存工作方法。
3. 点击“用于准备任务”，核对原计划、同一仓库、起始版本和已批准模型，再准备任务。技能随这份固定方法装配给兼容 Worker；不需要部署另一个“原型 Worker”。
4. 若要 Worker 运行或预览演示，原方法需声明对应工具需求，原政策需允许具体命令或预览操作。当前受控命令仍按登记的命令配置执行；勾选技能不自动提供 shell、浏览器或运行服务的权限。

准备成功只表示任务已创建；使用原任务进度和正式交付核对结果。额外 Skill 从平台公共资产目录自动进入现有选择项，本次未增加新的页面、配置 Schema 或 HTTP 接口。

<a id="optional-skills-两种按需方法"></a>
##### 两种按需方法

| 任务问题 | Skill 指导的实际产物 |
| --- | --- |
| 状态、规则、API 或数据模型是否合理 | 最小逻辑模型和可交互的文本入口；展示当前状态、可用动作、拒绝原因、重置及退出方式 |
| 页面如何组织、交互如何工作 | 复用现有视觉风格的可运行 UI 原型；需要比较时提供有结构差异的变体、切换和可观察的模拟交互 |

Worker 先明确问题，再制作最小原型，使用内存/模拟数据，提供实际文件位置、单一入口或启动命令、交互/重置说明，并在原报告内给出观察、建议与未验证项。只加载与当前问题相关的 UI 或逻辑参考。

任务没有执行权限时，可以交付原型代码及启动说明，明确标记未运行；没有写权限时应报告缺口，不能声称已制作文件。真实数据库、外部写入、下载依赖、启动服务或浏览器操作均沿用原有授权边界。

原型支持设计判断，不代表生产验收。不会因选中方案而自动合并、发布、删除其它方案或创建分支。推广到生产与清理保留正常任务决策和权限。

<a id="optional-skills-装配与版本"></a>
##### 装配与版本

平台资源为 `worker-skills/prototype/SKILL.md`、`references/logic.md`、`references/ui.md`，显式加入文件清单。目录新增公共 `prototype-v1` 文本资产及摘要；原有九个资产、十一份主方法和配置协议保持。

已有组合链把附加引用加入方法的 protocolSkills 和固定 Skill 集合，SkillFiles 按原规则保存完整文件。原主 primarySkill/角色保持；`index.profiles` 不新增 prototype。已创建任务和原配置不被自动改写；三语言独立部署副本与平台资源保持一致，但动态配置执行仍遵守现有语言/后端支持范围。

本次只增加技能和装配资源。静态/离线编译不证明真实模型、工厂实例、选择页面、Worker 或原型预览已经运行通过；部署更新后新任务才能按正常流程使用它。

<a id="delegation-methods"></a>
### 委派判断、证据交接与执行记录


FD-043 将文章中适合现有平台的部分落为可配置技能、规划与交接方法，以及当前账号的只读执行记录。角色内仍由同一个 Worker 使用多个技能；需要跨 Worker 时，仍交给平台图编排。

<a id="delegation-methods-怎样使用"></a>
#### 怎样使用

在 `/ui/configurations?view=roles` 组合角色时，为需要判断工作边界的步骤选择“委派判断”（`delegation-planning`）。也可以在原“自定义工作方法”的附加技能中选择它。它与 `research`、`codebase-design`、`handoff` 等技能组合使用，既有技能数量上限不变，无须增加 Worker 类型或进程。

例如，“方案研究与设计”角色可以先判断问题是否需要独立资料研究，再研究、比较接口并交接。技能在原任务结果中给建议：选择什么方式、理由是什么、输入和完成条件有哪些、由谁消费结果、怎样合并结论。它不直接启动代理、创建任务或切换模型。真实派发仍需现有平台任务和授权。

| 工作情况 | 适合的方法 |
| --- | --- |
| 连续调试、证据高度共享、后一步依赖前一步决定 | 留在当前 Worker，保留完整状态 |
| 有独立问题、明确输入与来源范围，可交付有引用的结论 | 建议隔离研究，交接关键决定及原证据位置 |
| 需要独立判断自己产出的风险 | 建议独立审阅，不用输入 token 数量限制审阅价值 |
| 问题能分开、共享接口已固定，结果有明确合并责任人 | 提出有边界的并行方案，列出依赖、失败和合并条件 |

模型建议只能使用任务提供的已批准配置或表达所需能力，不修改当前固定模型。缺权限、来源或执行能力时报告缺口。技能选择不授予网络、命令、写入、Git、额外重试或新的预算。

<a id="delegation-methods-交接保留什么"></a>
#### 交接保留什么

规划、共享工程协议及 `handoff` 增加了证据索引方法：把主要结论连到原来源、精确版本和位置，记录实际观察、限制、反证、已作决定及下一位消费者。原始数据与产物留在原位置，摘要只提供入口。关键决定可以有理由地重新读取；摘要不能覆盖正式输入、未知操作或已消耗的执行授权。

这些方法使用现有描述字段，不引入新的结果顶层格式或角色内步骤状态。Worker 自报完成、自己复查或交接摘要均不等于独立验收。

<a id="delegation-methods-查看实际记录"></a>
#### 查看实际记录

需要在运行中补充工作或比较探索方案时，可从执行记录进入 [Worker 工作台](#workbench)；原观察页继续只读，新输入仅在明确支持的尝试上开启。

打开 `/ui/configurations?view=observations`，也可以从组合角色页或自定义工作方法区进入“执行记录”。页面只读当前登录账号对应 Owner 的最多最近 100 个已建账本的尝试，按尝试创建时间排序，手动刷新。

每行关联任务、尝试、固定工作方法、实际选择的模型配置与后端，以及累计输入/缓存/输出 token、已存耗时和费用、执行状态和 Worker 上报结论。展开可查看固定配置、结果版本、正式交付摘要和来源引用，以及未运行检查、未决项数量。交付来源最多列出 16 项并显示总数；不自动打开外部地址。

| 字段或缺口 | 含义 |
| --- | --- |
| 输入与缓存 | 缓存是输入的子集，不再次相加；未知用量或未开始计量不显示为已知零 |
| 耗时与费用 | 显示已有值，不推算运行中的最终值；费用为微单位并保留原计价单位，缺值显示未知 |
| UNKNOWN 标记 | 与已有值并列；人工校正可能补充值而保留原未知标记 |
| 上报结论 | Worker 的原结论，不是独立质量分数或验收结果 |
| 同结果再次读取 | 同一尝试中，成功 READ 且资源和结果摘要相同的额外次数；不是所有读取或浪费判定 |
| 无记录 | 不代表未执行；页面不是全局汇总 |
| 启动开销、协调比例、真实质量分数 | 尚未采集，不填估计值或从 verdict 推算 |

接口是已有受保护路径上的 `POST /api/r1/authority/execution-configurations/state?kind=observations`，请求 `{}`，响应 `aiw.execution.observations.v1`。沿用真实浏览器会话、CSRF、操作角色及服务器 Owner 校验。它不返回凭证、lease token、机器会话、完整任务说明、命令参数或完整结果正文，不写入账本或改变预算策略。

<a id="delegation-methods-兼容与验证边界"></a>
#### 兼容与验证边界

只追加一个公共技能资产。原十九个资产、十一份默认方法与启动 profiles 保持；方法资源更新会产生新文件包 manifest。新任务冻结当时的文件，旧配置及已有任务、重试和续行保留原冻结字节，不被追写。三语言独立技能副本同步，不因此增加动态配置后端。

不采用固定 1 万 token、0.3 开销比、“节省 60%”或品牌型号路由规则，也不增加自动派发器、预算门禁、数据库表或迁移。回退旧平台后新记录页不可用，原账本不删除；旧目录没有新技能时，暂停创建/准备引用新技能的配置，不偷偷换默认技能。

静态证据和生产源码编译只能支持结构与编译结论。模型是否按方法执行、数据库查询、实际浏览器显示及回退效果需要后续有界运行证据，本次不部署或运行真实任务。

<a id="delegation-methods-来源与取舍"></a>
#### 来源与取舍

用户提供的[Harness/Sub-Agent 文章](https://www.heyuan110.com/zh/posts/ai/2026-04-13-harness-subagent-architecture/)是此次吸收入口。前一轮已结合 [Cognition 的多代理风险分析](https://cognition.ai/blog/dont-build-multi-agents)、[Claude Code 子代理说明](https://code.claude.com/docs/en/sub-agents)及 [Anthropic 多代理研究系统经验](https://www.anthropic.com/engineering/multi-agent-research-system)核对边界。本实现吸收工作拆分、隔离和可追溯交接的方法；具体性能数字与其他产品的调用机制不作为本平台的保证或规则。

<a id="skill-files"></a>
### 平台管理的员工技能文件集


运行时不以Codex/OpenAI Agents SDK的精确版本相等作为准入条件；记录实际安装版本，按所需接口和已有适配器合同处理兼容问题。编译不证明任意SDK版本均已验证兼容。

FD-030 将平台任务的 Skill 规范源集中到 `src/main/resources/worker-skills/`。显式 `index.json` 声明文件和各主 Skill 的协议依赖。内置文本目录 `execution/software-catalog.json` 的原文本摘要保持原义；文件集另有清单摘要。修改文件集会形成新的 `files-<manifestDigest>` 版本。

任务创建时保存完整版本，已有任务、同 Task 重试、正式问答续行和 Workspace 替换不会追随新版本。

使用平台技能文件集时，控制平面和员工均须支持该契约。既有任务沿用创建时的契约。要求 `skill-files-v1` 的任务由具备该能力的员工领取，并读取固定文件集。

| Worker | 新平台文件集消费 | 说明 |
| --- | --- | --- |
| Python | OpenAI Agents / Codex App Server | 静态 Profile 和既有动态配置；动态配置仍要求原 guard、模型、预算和权限合同。 |
| TypeScript | OpenAI Agents / Codex App Server | 静态 Profile；不因此实现 Python 的 config-v1/guard-v1。 |
| Go | OpenAI API / Codex App Server | 静态 Profile；不因此实现 config-v1/guard-v1。 |
| TypeScript / Go Codex CLI | 不支持新平台文件集任务 | 保留原独立本地 Profile 资源入口；无动态资源读取工具，不宣告新能力。 |

员工适配器自动声明 `skill-files-v1`，禁止通过 `AIW_WORKER_CAPABILITIES` 手工声明。Python 启用 `AIW_DYNAMIC_CONFIG=true` 时须同时启用 `AIW_EXECUTION_GUARD=true`，按平台下发的文件集读取技能。

`AIW_PROCESS_SKILLS_ROOT` 和本地 Profile 加载用于独立部署的旧合同。平台 Claim 传入固定文件集时，版本由平台记录决定。资源上传按平台技能管理流程处理。

受认证的 Claim 响应通过 `skillFiles` 发送 `protocol`、当前 `taskId/attemptId`、独立 `references` 和 `packages`。所声明的文件字节随响应完整发送，增大了响应体。读取在本地完成，无需另行下载或预装资源库。

本次尝试在内存中保留已校验的字节。员工通过只读工具按需读取辅助文件，实际内容以传入的固定版本为准。平台保留任务所引用的版本和绑定，直至用户显式清理整个任务历史。

每个包的字段为 `protocol/ref/version/source/ownerId/repositoryRef/assetVersion/assetDigest/manifestDigest/files`。`source=platform-builtin` 表示公共内置包，owner/repository 必须为空；

`platform-asset` 必须与固定配置的 owner/repository 一致，且原 Skill 资产的 ref/version/文本 digest 必须匹配。TS/Go 静态 Profile 消费者仅接收公共内置包；私有配置资产仍由已有 Python 配置路径消费，不能借资源共享越权领取其他所有者配置。

`files` 按 ASCII 路径字节序排序，每项是 `path/size/sha256/base64`，保留原始字节和相对路径。清单 SHA256 的输入为逐文件拼接的 ASCII `path<TAB>size<TAB>sha256<LF>`。仅允许 `[A-Za-z0-9._/-]` 路径字符，拒绝绝对路径、反斜线、点段、空段、设备名、尾点、`.git`、大小写/文件目录冲突；必须有精确 `SKILL.md`，入口须为 UTF-8。

每包最多128文件、每文件1MiB、每包4MiB、每任务16包/8MiB。原资产登记接口32KiB请求及配置512KiB上下文上限仍适用，这些更窄限制不会因文件集而解除。

自定义 Skill 可沿用资产登记接口，以文本形成仅含 `SKILL.md` 的包；显式完整文件集使用 Asset.content 的 JSON 文档 `{"protocol":"aiw.skill.files.v1","files":[...]}`，正文的原文本 digest 与内部文件/清单 digest 分别校验。JSON文档不能以文本方式静默回退。身份/配置版本仍按既有不可变登记合同；公开内置与私有资产来源明确区分。

Runtime 对主技能、工程协议及无法可靠提取描述的入口保留全文；其他已选技能先注入有界摘要、固定版本及声明文件索引，使用前须读完整 SKILL.md。调用 `read_skill_file(ref,path,offset,limit)` 读取入口或辅助文件；offset/limit 按字节计，limit 为1–8192。返回 `encoding=base64`、分页字节、完整文件 SHA256、size、offset、nextOffset 和 complete；

二进制也不损失字节。工具只能读本次声明文件，没有目录枚举、写入、脚本执行或工具注册功能。取消/Lease丢失继续由原 Attempt/心跳处理；问答暂停关闭资源工具。App Server 不支持动态工具时明确报错，不能改用 CLI 或本地目录继续。

本文件描述实现合同。编译/静态审查不能证明真实 SDK、App Server、数据库、并发、取消或模型运行通过；实际证据见 FD-030 报告。

<a id="skill-files-从宿主工程技能吸收方法"></a>
#### 从宿主工程技能吸收方法

FD-040 将设计、架构、领域建模、诊断、冲突修复、研究、交接、教学和文章编辑登记为九个完整可选 Skill，各包入口进入 `index.files` 和公共目录，不改主 Profile。与 prototype 一起配置给现有 Worker；参见[附加技能配置指南](#optional-skills)。

FD-039 新增可组合的公共 `prototype` 技能包（入口、逻辑与 UI 三文件），通过原有附加 Skill 目录装配给现有 Worker；不增加主角色或工具权限。新目录资产仅追加 `prototype-v1`，旧资产和方法保持，使用步骤见[原型制作技能](#optional-skills-原型制作)。

FD-038 将 `.agents/skills` 的可复用方法适配到既有 Worker 角色，详见[来源与去向矩阵](#skill-methods)。现有拆分、审阅、诊断和测试方法上补充局部步骤、交接/修订覆盖、决策聚焦和按需 Skill 编写参考。入口与辅助文件保持各自声明，本文不授权宿主 FD 命令、代理、测试、安装或发布。

编码步骤和继续说明使用现有报告字段；没有新增平台持久 TODO、恢复状态机或输出协议。新增参考进入 `index.json`，本次修改同步到三语言同名独立部署副本。受影响文件集产生新 manifest 版本，既有已冻结任务仍使用旧内容。`execution/software-catalog.json` 的历史文本资产版本/摘要继续保持原义，不把它称为更新后文件集的完整正文。

<a id="skill-methods"></a>
### 员工技能方法的来源


FD-038 比较 `.agents/skills` 的 27 个技能入口与平台技能库，按执行角色适配方法。宿主 FD 流程适合管理从规划到本地交付的完整工作；平台 Worker 的优势是固定输入/技能版本、单任务职责、工具准入和正式结果。两者适合互补，不能把宿主权限一同复制给 Worker。

平台此前已有拆分、四维审阅、测试预期值推导、诊断和冲突处理方法。本次补充任务内步骤、交接及证据失效、决策聚焦、验收变化影响和 Skill 内容编写；不是重新导入一套重复流程，也未验证模型产出质量一定提高。

<a id="skill-methods-来源与去向"></a>
#### 来源与去向

表中“已有”表示保留原方法；“增量”表示本次补充；“排除”表示该宿主动作不成为 Worker 能力。27 个入口均分类；重点对比读取 FD 共享 workflow/testing、handoff、writing-great-skills、grill-with-docs、设计及诊断等相关正文，未把所有入口的全部辅助资源当作已逐字审计。

| 源技能 | 平台角色与适配结果 |
| --- | --- |
| fd-workflow | 已有规划拆分和边界；增量为编码局部步骤、验收变化影响、交接复核。排除 FD CLI、worktree、自动交付/归档。 |
| fd-review | 已有四维审阅；增量为旧结论覆盖范围与实际修订核对。平台接收审阅提案，Worker 不批准自己的结果。 |
| fd-test | 已有独立预期值与风险选择；增量为验证缺口和授权的明确下一步。无默认测试执行。 |
| fd-release-gate | 吸收发布目标环境/风险/缺失证据的边界到阶段审阅说明；不新增发布角色，不以代码 PASS 代表可部署。 |
| code-review | 保留实际调用链及 Correctness/Standards/Spec/Evidence，补充重复发现与修复覆盖；不复制双代理调度。 |
| codebase-design | FD-038 吸收职责、接口、代表调用及错误场景；FD-040 补成完整可选 Skill，含接口草图、方案比较、调用者影响和测试边界。 |
| improve-codebase-architecture | FD-038 吸收现状/局部方案及复杂度转移检查；FD-040 补成完整可选 Skill，按真实结构摩擦给渐进方案及迁移成本，不默认重构。 |
| diagnosing-bugs | FD-038 吸收症状/原因、有限实验和失败交接；FD-040 补成完整可选 Skill，含原因分类、证据/反证、受控实验与候选修正，保留诊断及重试边界。 |
| resolving-merge-conflicts | FD-038 吸收共同基线、双方意图与现场保留；FD-040 补成完整可选 Skill，按真实在途操作处理有证据的冲突，不自动 reset/abort 或绕过适配器。 |
| tdd | 已有规则驱动 oracle 和实际 Red/Green 证据；仅在已选定且获准任务使用，不强制每项工作采用。 |
| issue-management | 已有问题/价值/范围/验收提案；增量区分可继续工作与关键未决项，不由 Worker 建立 Issue 生命周期。 |
| domain-modeling | FD-038 吸收术语/状态/不变量和反例；FD-040 补成完整可选 Skill，含概念边界、所有权、关系及决策影响，区分代码现状与确认规则。 |
| grill-with-docs | 增量为一次优先解决一个高影响决策、已确认答案复用、材料不足时说明来源。 |
| grill-me | 只吸收质疑假设与检验边界；排除无止境追问，保持目标讨论最多三问。 |
| grilling | 同上；需求 Worker 返回正式澄清提案，不直接联系用户或另开访谈。 |
| triage | 保留真实问题和来源，检查“类似”是否真已解决；增量到需求澄清，不代替需求/计划审批。 |
| to-spec | 已有确认规则的可观察场景；增量区分提案、既有行为和确认决定，不擅自写稳定规格或覆盖旧基线。 |
| research | FD-038 吸收主要来源与事实/推断；FD-040 补成完整可选 Skill，执行有边界的资料研究并给可追溯结论，不自动联网或启动研究代理。 |
| prototype | FD-038 吸收单一问题/范围/退出标准和证据限制；FD-039 补充完整可选 prototype Skill，配置给既有 Worker 实际制作 UI/逻辑原型，保留原角色、权限和输出。 |
| handoff | FD-038 增量到共享交接协议；FD-040 补成完整可选 Skill，含实际结果、原修订/操作、剩余权限和恢复核对，不派发下一角色。 |
| ask-asu | 只吸收从已提供正式记录核对现状和下一步；排除 aiw ask、代理调用与编排权限。 |
| writing-great-skills | 增量为共享按需 Skill 编写参考：触发/非触发、输入输出、边界、短入口、明确资源和诚实评估。 |
| teach | FD-038 吸收分层说明；FD-040 补成完整可选 Skill，提供目标、例子、练习、答案和基于真实反馈的调整，不新增教学 Worker 或隐式课程状态。 |
| edit-article | FD-038 吸收清晰措辞和证据表达；FD-040 补成完整可选 Skill，可在原任务范围内修订给定文章的结构/逻辑/表达，保留作者意图及事实，不默认发布。 |
| setup-project | 只保留尊重现有仓库规则；排除初始化项目、安装宿主指令与环境修改。 |
| github-issues-management | 排除服务连接、外部 Issue 状态与发消息；本次没有授予平台 Worker 外部写权限。 |
| publish-github-issue | 排除外部发布与同步；本次只维护本地技能资源。 |

FD-040 九项完整附加技能的选择和边界见[配置指南](#optional-skills)。上述 FD-038 结果作为原方法来源保留，新增技能仍服从既有主角色及输出。

<a id="skill-methods-worker-如何使用"></a>
#### Worker 如何使用

编码者在原报告/交接的描述字段内记录少量有验收对应的步骤、已完成结果、阻塞和下一步。开始或续行先核对正式任务版本、工作区/代码基线与原操作结论。局部清单是派生说明，不是平台持久 TODO，也不证明每个步骤已被强制执行；不要求每个工具调用产生一份文档。

需求、设计、规划、审阅、验证只加载本角色相关的方法段落。目标讨论直接在原 REPORT 中给澄清建议；它不执行代码、创建流程或批准范围。存在未决项时独立工作可以继续，但不得把受阻验收项标成完成。

Skill 编写参考仅在任务本身涉及 Skill 内容时加载；不会因为发现可复用知识就写入共享库。工厂仍只组装已登记配置，工具与生命周期权限不由提示授予。新文本保留原 Artifact/REPORT/VERDICT 格式，不新增顶层输出字段。

<a id="skill-methods-资源与验证边界"></a>
#### 资源与验证边界

平台规范源仍为 `src/main/resources/worker-skills/`，新增辅助文件进入显式 `index.json`，本次改动同步到三语言同名独立部署副本。受影响包会有新的 `files-<manifestDigest>`；旧任务、重试与正式续行继续使用原冻结文件，不被本次覆盖。

`execution/software-catalog.json` 保留既有文本资产版本/摘要，原文本合同与新文件集版本分别核对。目录中的旧文本不是新提示全文；支持平台文件集的 Worker 使用 Claim 固定字节。旧独立部署使用更新后的本地副本，版本选择仍依其原合同。

静态路径/摘要/副本检查和离线生产资源编译只能支持结构一致性；未运行模型对照评估、真实 Worker、恢复、工具、测试或发布验证。若要比较方法效果，需要另行授权代表性任务的有界评估，不能凭提示文件更新宣称效果提升。
