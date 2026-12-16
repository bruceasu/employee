# Python 流程员工实现说明

本文面向维护 Python 员工项目的开发者，沿一次任务领取说明配置、工作区、模型调用、交付及中断恢复。安装和启动参数见[部署说明](../README.md)，首次阅读源码和本机测试入口见[开发接手指南](GETTING-STARTED.md)。

## 1. 系统边界与模块

Java 控制平面拥有任务与尝试的状态、匹配规则、租约、审批及继续执行的决定。Python 员工持有一次尝试的执行资源，按领取响应准备材料、运行模型和工具，再通过协议回报。员工本地的会话、锁与日志可用于核对实际发生的事。

| 模块 | 职责与入口 |
| --- | --- |
| `process_worker.py`、`managed_worker.py` | 分别用于手动启动和 Agent 工厂托管，最终调用同一个 `main()`。[手动入口](../process_worker.py)、[托管入口](../managed_worker.py) |
| `aiw_worker/worker/` | `WorkerConfig`、`ControlPlaneClient`、执行槽、任务心跳、`Attempt`、证据及结果提交。[执行入口](../aiw_worker/worker/process_worker.py)、[尝试生命周期](../aiw_worker/worker/worker_runtime.py) |
| `profiles/`、`aiw_worker/workspace/` | 描述场景与交付形式，验证技能文件，选择工作目录，生成交接清单。[场景配置](../profiles/)、[工作区](../aiw_worker/workspace/plan_workspace.py) |
| `aiw_worker/models/` | 统一模型运行接口、Codex App Server 和 API 实现，处理凭据、图片及请求用量。[运行接口](../aiw_worker/models/agent_runtime.py) |
| `aiw_worker/runs/` | 冻结配置、运行通道、人工输入、正式问题、上下文投影与完成校验。[运行协议](../aiw_worker/runs/run_contract.py) |
| `aiw_worker/tools/` | 宿主工具、授权核对、受控操作、进程收尾与并发协调。[受控工具入口](../aiw_worker/tools/execution_guard.py) |
| `aiw_model/` | 员工和控制平面共用的 [Codex 通信](../aiw_model/codex.py)和[图片校验](../aiw_model/images.py)。Maven 将这部分代码打入 JAR。 |

## 2. 启动、登记和并发

`WorkerConfig.from_env()` 读取启动环境，检查运行后端、仓库引用与路径、并发槽数以及运行时设置。默认后端是 `codex-app-server`，默认并发为 1。仓库引用和路径要成对提供。场景能力来自代码加载的 Profile，协议能力由对应适配器声明。

手动入口直接调用 `main()`。工厂由 Java 的 `ManagedWorkerProvisioner` 选定解释器和源码位置，启动 `managed_worker.py`。托管入口原子更新状态文件。注册成功后写 `READY`，正常退出写 `STOPPED`，异常写 `FAILED` 和固定错误码。状态文件用于诊断进程，具体任务状态从 Plane 查询。[托管进程实现](https://github.com/bruceasu/aiw-de/blob/develop/src/main/java/me/asu/aidev/execution/config/ManagedWorkerProvisioner.java)

`ControlPlaneClient` 在基址后拼接 `/api/r1/worker-protocol/v1`，用 JSON 发起 POST。环回地址可用 HTTP，远程须用 HTTPS，客户端拒绝重定向。注册提交员工标识、运行时类型、能力和并发上限。声明 `execution-config-v1` 的员工还登记配置能力及指纹。领取附当前登记能力的摘要。[Java 协议入口](https://github.com/bruceasu/aiw-de/blob/develop/src/main/java/me/asu/aidev/worker/protocol/http/WorkerProtocolV1Controller.java)

主线程注册后启动 `max_concurrency` 个 `ProcessSlot`。每个槽串行执行一次领取和处理循环，空队列的 HTTP 204 进入轮询等待。员工心跳维持进程在线状态，`LeaseHeartbeat` 为各在途任务续租，也回传模型会话标识。

第一次停止信号令员工停止领取并排空在途任务，第二次触发强制取消。主线程尽力告知 Plane 排空和下线，中间等待执行槽退出。槽发现无法确认的资源终态时也会停止进程领取。

## 3. 一次尝试的主线

`ProcessSlot._execute_task()` 是执行编排入口。`Attempt` 在发送 `start` 前建立，持有单调时钟期限、取消状态、能力、指令版本和本地证据。默认期限为 900000 毫秒，可由 `AIW_WORKER_ATTEMPT_TIMEOUT_MS` 配置。

领取响应中的 `taskId` 标识业务任务，`attemptId` 标识本次尝试，`leaseToken` 用于续租、回报及绑定受控操作。`instructionRevision` 用于核对指令版本。会话 ID 来自后端回调，在模型会话建立后送入后续任务心跳。

```mermaid
sequenceDiagram
    participant P as Java 控制平面
    participant W as ProcessSlot
    participant L as 工作区与本地证据
    participant R as AgentRuntime
    W->>P: claim
    P-->>W: 任务、尝试、租约与固定输入
    W->>L: 建立 Attempt 证据目录
    W->>P: start，登记适用的模型配置
    W->>W: 启动任务心跳，解析场景与权限
    W->>L: 校验输入，准备并锁定工作区
    W->>R: AgentRunRequest
    R-->>W: 会话回调、模型终态与输出
    alt 可交付报告
        W->>L: 校验报告，保存交接与证据
        W->>P: complete，提交报告和引用
    else 需要回答或审批
        W->>P: 确认等待记录及交还本次执行
    else 失败或执行状态待核对
        W->>L: 记下实际失败阶段与资源终态
        Note over W,P: 仍持有租约且结论可确认时上报失败或停止
    end
```

### 场景与模型选择

静态场景由 `ProcessProfile` 从 TOML 加载，限定 `EXTERNAL_WORK`、能力、主技能、附加技能、执行说明、可写标记和结果类型。`_profile()` 在任务所需能力与本进程能力的交集中寻找唯一匹配，并核对任务的 `skillRef`。场景由任务选择，同一进程可处理多种场景。[场景加载](../aiw_worker/worker/process_profiles.py)

若领取响应带 `executionConfiguration`，`execution_configuration.load()` 校验内容 UTF-8 字节的摘要、协议、固定技能、知识和工具声明，构造本次使用的场景。受控任务还对照 Plane 的固定执行快照。配置或资源不匹配会在调用模型前失败。[冻结配置实现](../aiw_worker/runs/execution_configuration.py)

`choose_ai_profile()` 先按后端筛选批准的模型配置。有指引却无兼容项时拒绝执行。上次失败类别为 `MODEL_ERROR` 或 `OUTPUT_INVALID` 时可选择列表中的下一项，其他失败沿用原项。无冻结配置时，还可应用普通步骤的模型与强度偏好，仍须满足批准配置的限制。[模型偏好](../aiw_worker/models/ai_preferences.py)

普通路径在收到明确的参数拒绝、符合代码中的安全条件时，允许回退到默认模型或强度再试一次。这个分支只处理模型参数。平台按前次失败选择模型属于新尝试的配置过程。

## 4. 工作目录、隔离与交接

当前主线使用 `PlanWorkspace.materialize()`。它解析任务的 `location`，有固定规范路径时核对 `workspaceCanonicalPath`。随后验证上游清单及检查点。属于同一 Plan 位置的可用上游工作目录可以作为起点，检查点优先于普通交接。[工作区实现](../aiw_worker/workspace/plan_workspace.py)

| 情形 | 目录选择与用途 |
| --- | --- |
| 纯模型任务 | 目标讨论或工作流推荐等任务使用独立的 `.ai/sandboxes/` 目录，运行时只产出模型文本。 |
| 普通 API 文字工作 | 满足对应 Plan 和 `general-work` 条件时，使用尝试级目录。续行根据经过验证的检查点恢复先前目录。 |
| 可从干净 Git 状态隔离的任务 | 允许 Git 且起点符合条件时，在 `.ai/worktrees/` 创建基于当前提交的 detached worktree。 |
| 普通报告或审查 | 按条件用独立 worktree 或复制工作目录，临时修改可留在执行目录，正式结果按场景提供报告或判定。 |
| 未隔离的文件任务 | 使用已验证的实际源目录，在目录锁下串行执行。 |

工作区准备同时使用两类锁。`DirectoryLock` 用文件系统目录记录具体尝试的占用，接续时只能回收 `stoppedAttempts` 中经确认的持有者。`workspace_lock()` 以规范路径为键，在同一进程内限制并发访问。两者等待时都检查本次尝试的取消和期限。

目录隔离与工具授权分别生效。普通 Codex 的默认 `danger-full-access` 继承进程账号权限，独立执行目录用于组织工作文件。受控路径则通过宿主代理和批准的工具限制操作。具体启动模式见[工作区权限](../README.md#工作区权限)。

工作区具有 Git 基线时，`finalize()` 根据场景处理本地提交并返回 `resultRevision` 与 `changedFiles`。只读结果路径校验基线与最终修订。没有 Git 基线时可用目录和清单交付。员工自主交付限于本地，远端发布由平台的独立流程处理。

`handoff()` 在 Plan 位置的 `.ai/handoffs/` 写入 `report.md` 和 `manifest.json`，按任务与尝试的键定位。清单记录工作目录、报告 SHA-256、判定、Git 结果和产物引用。向 Plane 回传相对清单路径及 SHA-256。长报告保存在员工设备，分支选择所需的结构化字段可继续出现在内联摘要。

## 5. 输入投影与上下文

模型请求由任务指令、固定工作方法、上游报告、工作区地址和允许的资源组成。普通路径在执行目录验证并读取 `AGENTS.md`、`CODEX.md`。受控任务通过获准工具读取项目指令。初始说明按 UTF-8 字节数检查输入预算。

| 输入 | 实现职责 |
| --- | --- |
| 技能文件集 | 校验固定引用、版本、文件与清单摘要。主技能及需要完整上下文的入口可整体进入初始说明。辅助文件由 `read_skill_file` 按需读取。[技能文件读取](../aiw_worker/workspace/skill_files.py) |
| 参考文件和上游材料 | 已验证的清单可进入初始上下文，支持的适配器通过 `Sources` 搜索或分页读取正文。正文是数据，权限继续由任务和工具政策决定。[上下文来源](../aiw_worker/runs/context_window.py) |
| 图片 | `modelImages` 传入明确选定的图片。当前校验上限为 4 张、解码后合计 512 KiB，接受 PNG、JPEG、GIF 和 WebP。员工校验 Base64 和摘要，再按后端能力转换为模型输入。[图片实现](../aiw_worker/models/model_images.py) |
| 对话历史与运行补充 | API 路径在回合历史中保留必要的输入、工具调用及结果关联。窗口投影和受条件控制的历史压缩由 `HistoryWindow` 管理。运行补充按回合边界准备和确认。[运行补充](../aiw_worker/runs/workflow_inputs.py) |

`AgentRunRequest` 把工作区、场景、模型参数、是否纯模型、有效授权代理和冻结输入交给后端。凭据读取器、用量 outbox 及原租约属于宿主元数据。上下文的摘要、原始材料和实际服务端 token 数分别记录。

## 6. 两个模型后端

两种适配器实现 `AgentRuntime.run(client, request, on_session)`，返回模型最终文本。回调登记会话 ID 及实现提供的中断句柄，供任务心跳和取消流程使用。任务交付状态在 `ProcessSlot` 处理。[共用接口](../aiw_worker/models/agent_runtime.py)

### Codex App Server

`CodexAppServerRuntime` 启动系统安装的 Codex CLI，以 stdio JSON-RPC 初始化服务、检查登录状态、创建 thread 和 turn，再处理匹配该 turn 的事件。会话适配负责中断和本地进程终止。Windows 使用 Job Object，Unix 使用新进程组。[App Server 适配器](../aiw_worker/models/app_server_runtime.py)、[Windows 进程封装](../aiw_model/windows_process.py)

受控 Codex 有两条实现路径。配置为 `host-actions` 时，`guarded_text_runtime` 读取模型返回的结构化操作，由宿主工具执行并将结果投影到下一回合。另一条路径由 `guarded_app_server` 使用 App Server 的受控协议与动态工具。两条路径均交由 `GuardBroker` 核对实际操作。

纯模型请求使用限制后的工作环境，并检查 App Server 暴露的功能与终态项目。检测到不允许的原生项目时会拒绝本次结果，例如 `CODEX_MODEL_ONLY_NATIVE_ITEM_DENIED`。[宿主工具协议](../aiw_worker/tools/guarded_text_runtime.py)、[受控 App Server](../aiw_worker/tools/guarded_app_server.py)

### API 与 OpenAI Agents

`OpenAIApiRuntime` 使用 SDK 的 Model 接口和工具定义，由 Python 维护回合循环。循环准备上下文、请求模型、处理函数调用，并写回工具结果。并行调用取决于实现配置和工具调度。进入收尾阶段后，可保留最后的模型请求用于产出报告。[API 运行时](../aiw_worker/models/openai_api_runtime.py)

API 连接的服务商与协议由 `api_connection.py` 决定。OpenAI Responses、托管 ChatGPT Responses 和 DeepSeek Chat Completions 有各自的运输实现。启用托管模型凭据时，`ModelCredentialProvider` 按本次租约与运行配置向 Plane 取得所需访问材料。作用范围与能力由相应后端声明。[API 配置](../aiw_worker/models/api_connection.py)、[凭据访问](../aiw_worker/models/model_credentials.py)

`ProgressMonitor` 根据可观察的读取、工具结果和工作产物判断有无进展。`CompletionValidator` 对候选报告做有界校验及修正，已知无效结果或重复错误会影响后续回合。模型请求失败、人工等待及无效报告由各自路径处理。[进展观察](../aiw_worker/runs/progress_monitor.py)、[完成校验](../aiw_worker/runs/completion_validation.py)

## 7. 授权、运行控制与人工续行

### 受控操作

任务要求 `execution-guard-v1` 时，`GuardBroker` 带租约读取固定执行上下文，并核对任务指令及版本。冻结配置声明的工具范围继续约束可调度操作。需要审批的请求进入平台审批流程，后续只按具体审批记录及目标版本执行已批准的操作。

一次需获准的操作先写本地意图，以操作 ID、参数摘要、租约及授权版本向 Plane 请求 `operations/begin`。获得允许执行的 `STARTED` 回执后，宿主才调用工具。完成时通过 `operations/finish` 提交状态、结果摘要及证据引用。无法确认的请求或实际效果保留待核对状态。[受控执行代理](../aiw_worker/tools/execution_guard.py)

命令检查以平台登记的命令 ID 和实际回执为准。完成报告会核对必需检查，缺少有效回执时报告 `REPAIR_REQUIRED`。共享 HTTP 工具按当前任务的已授予目录发现，访问由相应的工具运行时控制。[共享工具](../aiw_worker/tools/shared_tool_runtime.py)

### 运行通道和补充输入

`RunChannel` 通过 `/execution-run` 交换阶段、事件序号、回执和控制指令。受控路径在启用运行控制且后端匹配时绑定该通道。普通路径由 `native_run.open_run()` 先查询平台可用性，使用匹配的 Owner、运行配置和交接存储接入。

可暂停的位置、补充输入可见的时机及是否支持同次尝试续行由后端能力声明决定。API 路径可在适当回合合入运行补充，接收批次后区分已交给模型和结果未确认。普通 Codex 执行适用自己的控制边界。[运行通道](../aiw_worker/runs/run_channel.py)、[普通执行接入](../aiw_worker/runs/native_run.py)

### 正式提问与审批等待

正式问题使用平台问题 ID 及固定的接续依据。受控路径保存检查点，普通路径可从符合契约的缺输入报告构造问题并保存实际工作目录。等待中止模型或工具推进，随后交还本次执行。平台确认回答或审批后按原配置与检查点准备后续尝试。[受控提问](../aiw_worker/runs/formal_questions.py)、[普通提问](../aiw_worker/runs/native_run.py)、[工具审批](../aiw_worker/tools/tool_approvals.py)

## 8. 结果、失败与停止

`_completion_report()` 校验输出类型。报告须有内容，`VERDICT` 使用末行 `AIW_VERDICT:` 提供 `PASS` 或 `REPAIR_REQUIRED`。报告或交付文本可以明确说明受阻与未完成，交付的本地文件和报告判定各按对应契约处理。成员经验和技能修订建议从专用元数据块提取，正式报告保留业务正文。

正常收尾先完成报告验证、受控交付记录和本地清单，确认租约状态后保存终态证据，再调用 `complete`。在模型回合、报告准备、提交回执和进程退出这些不同的阶段，都可能产生不同的失败记录。

| 情形 | 代码处理 |
| --- | --- |
| 模型输出不符合契约 | 标记输出验证阶段。分清可报告的 `REPAIR_REQUIRED` 和无法接受的完成格式。 |
| 心跳失败或租约丢失 | 标记失去所有权，尝试中断活动会话并取消当前尝试。按原租约状态处理业务结果。 |
| 平台请求停止 | 尝试终止模型和工具。当进程终态已确认且没有占用中的受控操作时才回报停止确认。 |
| 交付请求回执不明 | 本地证据可已保存，日志记录 `report-unknown`。先核对 Plane 的实际状态和原交接。 |
| 工作区或进程不能确认收尾 | 标记 `resource_uncertain`，保留工作区和相关锁，记录 `WORKSPACE_PRESERVED` 并停止新领取。 |
| 问题或审批回执不明 | 记录交还结果待核对，依原平台记录、检查点和设备证据确认状态。 |

恢复时按 `workerId`、`taskId`、`attemptId` 和会话 ID 找回原执行。已记录操作结果、进程已停止、Plane 已接受交付是不同的证据。核对入口见[员工手册的恢复章](WORKER-GUIDE.md#operations-中断与恢复)。

## 9. 本地证据与请求用量

| 记录 | 内容及用途 |
| --- | --- |
| `.aiw-attempt-evidence/<目录>/owner.json` | 记录任务、尝试及所有权标记。证据根可用 `AIW_WORKER_EVIDENCE_ROOT` 配置，默认在回退工作区父目录。 |
| `events.jsonl` 和 `terminal.json` | 白名单事件含阶段、工具、参数或结果摘要、用量及终态。默认单次证据限 4 MiB。清理只处理具备有效所有权和终态标记且终态已超过 30 天的目录。 |
| `.ai/handoffs/` | Plan 工作位置中的报告和文件清单，供平台核对或后续员工读取。 |
| API `UsageOutbox` | 以请求 ID 保存模型请求开始和可观察的终态，再异步补报给 Plane。Windows 使用 DPAPI 包装，Unix 校验文件属主与权限。该队列带原租约，按员工和 Plane 身份读取。 |

使用量以模型实际返回的字段为准。输入、缓存、输出与价格采用各自的字段，缺失值保留未知。用量队列补报和业务结果提交分开处理。[证据实现](../aiw_worker/worker/worker_runtime.py)、[用量队列](../aiw_worker/models/model_usage_outbox.py)

## 10. 平台助手和维护定位

| 助手或维护场景 | 查看位置 |
| --- | --- |
| 经理为任务推荐运行配置或生成建议 | 控制平面通过独立的 Python 环境使用 Codex 或 OpenAI 兼容 API。[经理模型助手](https://github.com/bruceasu/aiw-de/blob/develop/src/main/python/platform_adapters/manager_model.py) |
| 工厂刷新或核对模型目录 | 本机助手经 App Server 获取目录和运行环境信息。[模型目录助手](https://github.com/bruceasu/aiw-de/blob/develop/src/main/python/platform_adapters/model_catalog.py) |
| 托管 OAuth 连接的验证、刷新或撤销 | 独立的本机凭据协议助手。[OAuth 协议](https://github.com/bruceasu/aiw-de/blob/develop/src/main/python/platform_adapters/model_auth_protocol.py) |
| 改动场景匹配或技能装配 | 查看 [Profile 测试](../test/test_process_profiles.py) 与[当前基线测试](../test/test_current_baseline.py)。 |
| 改动工作区保留、锁或检查点 | 查看[目录锁测试](../test/test_plan_workspace_lock.py)与[普通执行测试](../test/test_native_run.py)。 |
| 改动回合、完成校验、运行控制或用量 | 查看[完成校验](../test/test_completion_validation.py)、[受控完成](../test/test_guarded_completion.py)、[运行通道](../test/test_run_channel.py)和[用量证据](../test/test_evidence_usage.py)测试。 |

调试时先确认故障在哪一步。注册失败从主进程和托管状态文件查起。已领取任务而尚未调用模型时，从尝试记录查看配置、授权和工作区。模型返回后交付受阻时，检查报告判定、必需检查、租约以及完成回执。

本文依据仓库源码编写。实际部署环境和供应商行为以对应环境的验证证据为准。
