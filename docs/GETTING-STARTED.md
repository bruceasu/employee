# Python 员工开发接手指南

第一次接手时，可以先跑场景配置测试，再沿着 `process_worker.py` 读完一条任务的执行路径。理解这条主线后，可以按问题所在的环节找到对应模块。

需要核对完整执行链、模型后端、授权、交接或中断行为时，可查阅[Python 流程员工实现说明](IMPLEMENTATION.md)。

## 这个项目做什么

本项目是 AIW 的 Python 员工运行时。员工进程向 Java 控制平面注册，领取匹配的任务，准备工作区和任务资料，调用模型执行，再把结果提交给控制平面。控制平面负责调度、审批、任务状态和重试，员工通过协议领取任务、续租和交付结果。

控制平面为每个任务提供技能引用和所需能力。员工从 [场景配置](../profiles/) 中选择对应的默认技能和结果类型。任务带有冻结配置时，按该配置加载技能和获准的工具。

## 第一次在本地跑测试

准备 Python 3.11 或更新版本和 `uv`。从仓库根目录执行以下 PowerShell 命令，为 Python 员工创建虚拟环境并安装依赖。

```powershell
.\scripts\setup-uv.ps1
```

留在项目根目录，先跑场景配置测试。这个测试读取本地配置，不需要启动控制平面或登录模型服务。

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s test -t . -p test_process_profiles.py -v
```

Linux 或 WSL 可用 `./scripts/setup-uv.sh` 创建环境，再用 `./.venv/bin/python` 执行同样的 unittest 参数。全套测试的发现命令见 [README 的测试章节](../README.md#tests)。

## 沿着一条任务读代码

1. 手动运行根目录的 [`process_worker.py`](../process_worker.py)，或者由控制平面通过 [`managed_worker.py`](../managed_worker.py) 启动。
2. 根目录的启动脚本调用 [`aiw_worker/worker/process_worker.py`](../aiw_worker/worker/process_worker.py) 的 `main()`。它读取环境配置，向控制平面注册员工并启动执行槽。`ProcessSlot._run()` 循环尝试领取任务。
3. `ProcessSlot._execute_task()` 是单次执行的主线。它准备执行上下文、工作区和输入，在执行期间维持任务租约，然后把 `AgentRunRequest` 交给选定的运行时。
4. 运行时执行模型回合。默认的 `codex-app-server` 通过 Codex CLI 的 App Server 通信。`openai-agents` 走 OpenAI Agents SDK 或相应的兼容 API 路径。
5. 员工按任务场景的结果契约处理输出。`REPORT` 返回报告，`VERDICT` 返回判定，`DELIVERY` 交付工作区成果。需要用户输入、审批或停止时，也通过运行协议把对应状态交回控制平面。

## 工作目录与交付边界

普通工作区任务不再按场景设置只读。分析和审查也可以在各自的工作目录写临时文件。员工完成后只回传报告或判定，交付任务才提交工作区变更。排查临时文件的去向时，先区分任务实际运行的目录和交付清单指向的目录。

普通 Codex 任务默认以 `danger-full-access` 运行，拥有员工进程可用的宿主机文件和网络权限。独立的工作目录不是沙箱。OpenAI Agents 继续用现有的工作区文件工具，未接入 SDK 沙箱。带冻结授权的任务仍使用所批准的工具和权限。启动配置及区别见 [README 的工作区权限说明](../README.md#工作区权限)。

## 遇到问题先看哪里

| 要了解或修改的内容 | 先读这里 |
| --- | --- |
| 注册、领取、续租、任务提交 | [`worker/process_worker.py`](../aiw_worker/worker/process_worker.py) 中的 `ControlPlaneClient`、`LeaseHeartbeat` 和 `ProcessSlot` |
| 任务匹配什么场景、加载哪个技能、交付什么 | [`worker/process_profiles.py`](../aiw_worker/worker/process_profiles.py)、[`profiles/`](../profiles/) 和 [`skills/`](../skills/) |
| 模型调用、会话、回合失败 | [`models/agent_runtime.py`](../aiw_worker/models/agent_runtime.py) 定义共用接口。后端分别看 [`app_server_runtime.py`](../aiw_worker/models/app_server_runtime.py) 和 [`openai_api_runtime.py`](../aiw_worker/models/openai_api_runtime.py) |
| 控制平面的经理咨询、模型目录和 OAuth | [控制平面模型组件](https://github.com/bruceasu/aiw-de/tree/develop/src/main/python/platform_adapters/) 的三个入口随 JAR 交付，独立于员工环境 |
| 工作区、输入清单、锁和执行证据 | [`workspace/plan_workspace.py`](../aiw_worker/workspace/plan_workspace.py)、[`worker/worker_runtime.py`](../aiw_worker/worker/worker_runtime.py) |
| 受控工具能做什么、审批或提问如何回到平台 | [`tools/execution_guard.py`](../aiw_worker/tools/execution_guard.py)、[`runs/run_channel.py`](../aiw_worker/runs/run_channel.py) |
| 模型重复读取、循环和完成校验 | [`runs/progress_monitor.py`](../aiw_worker/runs/progress_monitor.py)、[`runs/automation_loop.py`](../aiw_worker/runs/automation_loop.py) 和 [`runs/completion_validation.py`](../aiw_worker/runs/completion_validation.py) |

调试任务时，先找到任务 ID、执行尝试和错误码。进程注册后一直没有领到任务，先对照任务所需技能、能力和仓库引用。已领到任务但未进入模型回合，先查工作区和输入准备。模型已经返回却没有交付，先看任务的结果类型、完成校验和租约是否仍有效。

## 需要联调时启动员工

先准备可连接的开发控制平面和员工凭据。需要访问 Git 工作区时，成对设置 `AIW_REPOSITORY_REF` 与 `AIW_REPOSITORY_ROOT`，并确认仓库引用与平台任务匹配。默认后端需要可用且已完成认证的 Codex CLI。连接地址、令牌和后端配置见 [员工环境变量](WORKER-GUIDE.md#environment)。

从项目根目录启动员工即可观察注册和领任务的流程。例如在 PowerShell 中运行：

```powershell
.\.venv\Scripts\python.exe process_worker.py
```

启动后先看控制台输出的 `registered worker=` 行，核对员工标识和能力。脚本会向配置的控制平面注册并开始领取任务，联调时使用开发环境。

修改协议字段、任务结果或权限行为之前，先查 [员工公共执行契约](WORKER-GUIDE.md#runtime-contract)。修改后优先从 [`test/`](../test/) 找一个与当前行为相关的测试，沿用既有的模拟对象和数据。
