# AIWDE Coding Agent — Small Software review (round 2)

The Coding Agent uses Python, Codex App Server and the OpenAI/DeepSeek API runtime. `python process_worker.py` defaults to software roles including requirements, architecture, planning, workspace execution, coding and verification. Set `AIW_WORKER_SCOPE=workflow` to serve the full existing native/guarded workflow contract, including general-work and Python goal discussion. The updated Control Plane uses this scope when optionally launching `managed_worker.py`. Independent registration is recommended. For Pi goal discussion use the separate TypeScript General Agent.

Use Python 3.11+, copy `.env.example` to `.env`, then use `./run.ps1` or `bash ./run.sh`. Both launchers prepare a local virtual environment and start the Worker. The existing uv setup scripts remain optional. See [review changes and validation](docs/AIWDE-CODING-OPTIMIZATION.md).

---

# Python 流程员工

Python 员工向 Java 控制平面注册，主动领取任务，准备工作区和任务资料，调用模型并提交结果。所有员工共用同一个启动入口。需求分析、编码和审查等场景由任务配置决定。

- 首次接手源码可阅读[开发接手指南](docs/GETTING-STARTED.md)。
- 首次安装或更新实例可按下面的部署步骤操作。

<a id="install"></a>

## 一、部署

### 准备环境

准备 Python 3.11 或更新版本和可连接的控制平面。`uv` 仅为使用下列旧部署脚本时所需。涉及 Git 工作区的任务还需安装 Git。

| 后端 | 需要准备 |
| --- | --- |
| `codex-app-server`（默认） | 在实际运行员工的账号下安装并登录 Codex。若不在 `PATH` 中，用 `AIW_CODEX_PATH` 指定可执行文件。 |
| `openai-agents` | 设置 `AIW_AGENT_RUNTIME=openai-agents`，为对应服务提供模型凭据。普通 OpenAI API 配置使用 `OPENAI_API_KEY`，兼容服务可按需配置 `OPENAI_BASE_URL`。 |

### 手动部署员工

首次使用时，从 [`.env.example`](.env.example) 复制到本目录的 `.env`，再核对 Plane 地址、员工编号、交付存储标识和工作目录。已有 `.env` 可直接编辑。连接远端控制平面时使用 HTTPS 和该员工的专属 `AIW_WORKER_TOKEN`。同一 Plane 的员工编号须各不相同。

**Windows PowerShell**

```powershell
if (!(Test-Path .env)) { Copy-Item .env.example .env }
# 编辑 .env 后启动
.\run.ps1
```

**Linux 或 WSL**

```sh
cp -n .env.example .env
# 编辑 .env 后启动
bash ./run.sh
```

两个启动脚本和手动的 `process_worker.py`、`coding_worker.py` 都读取本目录的 `.env`。启动进程已有的同名环境变量优先。含空格、`#` 或反斜杠的值建议用单引号，Windows 路径也可用 `D:/...`。将密钥留在本机 `.env` 或凭据环境中。

启动后，在日志中查找 `registered worker=`，再到控制台的「员工」页确认实例在线。先派发一条只需返回报告的任务，核对员工是否领到任务并提交结果。`AIW_WORKER_CAPABILITIES` 只填该机器实际具备的技术能力，场景能力会自动登记。

### 由平台托管启动

如果由控制平面管理员工，在控制平面主机上安装上面的 Python 环境。在「Agent 工厂」中配置模型后端、模型和虚拟环境里的 Python 可执行文件，并开启本机员工自动启动。托管入口使用 Plane 下发的配置。

控制平面用 `aiwde.agent-factory.worker-root` 找到员工源码目录。源码默认值 `../employ` 相对于 **Java 进程的工作目录**；AIW-DE ZIP 安装时由安装器设置包内的 `workers/process-python` 路径。如果从其他位置启动 Java，或将 Python 代码安装在别处，在控制平面的 Spring 配置中填写实际绝对路径，例如：

```properties
aiwde.agent-factory.worker-root=D:/apps/employ
```

也可在启动 Java 的环境中设置 `AIWDE_AGENTFACTORY_WORKERROOT`。该变量指向源码目录，Python 解释器仍在「Agent 工厂」中选择。

平台收到符合条件的任务时，用 Agent 工厂配置的 Python 执行该目录下的 [`managed_worker.py`](managed_worker.py)，同时把该目录设为子进程的工作目录。入口随后导入 [`aiw_worker.worker.process_worker`](aiw_worker/worker/process_worker.py) 并启动员工。因此，只复制入口脚本不足以运行，源码包、`profiles/` 和 `skills/` 要一起部署。

经理咨询、模型目录和 OAuth 由控制平面 JAR 内的模型组件处理。仅部署远程员工时，控制平面主机无需安装本目录。`aiwde.plane-runtime.python` 独立于工厂的员工解释器。

### 工作区权限

普通任务不按场景区分工作目录的读写权限。分析和审查可以在独立工作目录写临时文件，员工只提交报告或判定。需要提交工作区变更时，由交付任务按任务契约处理。

| 执行方式 | 当前行为 |
| --- | --- |
| 普通 Codex 任务 | 默认 `danger-full-access`，继承运行员工的宿主账号的文件和网络权限。独立工作目录只是执行位置，无法阻止模型访问其他宿主路径。 |
| 普通 OpenAI Agents 任务 | 使用员工现有的工作区文件工具。工作区任务可读写工具所指向的目录，未接入 SDK 沙箱。 |
| 带冻结授权的任务 | 按任务的执行保护策略使用获准的工具。详见[受控执行部署指南](docs/WORKER-GUIDE.md#execution-guard)。 |

平台托管的 Codex 员工执行受控任务时，如果没有专用受控目录，会使用 `host-actions` 模式，由宿主工具代理执行获准的文件和 Git 操作。价格采集器修复沿用自己的授权和临时工作区，其结果仍需管理员审查。

<a id="codex-app-server-migration"></a>

## 二、模型与运行配置

| 配置 | 说明 |
| --- | --- |
| `AIW_AGENT_RUNTIME` | 选择 `codex-app-server` 或 `openai-agents`。旧的 `codex-sdk` 已移除。 |
| `AIW_WORKER_MAX_CONCURRENCY` | 同一进程的领取槽数，默认 `1`。需要独立评审时按平台规则使用不同员工标识。 |
| `AIW_CODEX_APPROVAL_MODE` | 默认 `deny-all`，也接受 `never`。两者都会拒绝 Codex 原生审批请求。 |
| `AIW_CODEX_SANDBOX` | 普通 Codex 任务默认 `danger-full-access`，也可显式选择 `read-only` 或 `workspace-write`。纯模型请求仍不开工作区工具。 |
| `AIW_OPENAI_MODEL`、`AIW_OPENAI_REASONING_EFFORT` | 设置 API 后端的默认模型与推理强度。冻结任务使用它自己的模型配置。 |
| `AIW_OPENAI_PARALLEL_TOOL_CALLS` | 默认 `true`。接入只支持顺序函数调用的网关时设为 `false`。 |
| `AIW_PROCESS_SKILLS_ROOT` | 覆盖内置技能目录，目录中须包含任务引用的技能包。 |

更多变量和 Python 的秒级超时配置见[员工环境变量](docs/WORKER-GUIDE.md#environment)。员工结果协议只交付本地 Git 修订。App Server 按执行尝试管理临时会话，Windows 使用 Job Object，Unix 或 WSL 使用进程组。

## 三、任务如何执行

1. 员工登记运行方式和可执行能力，控制平面按能力、租约和任务限制分派 `EXTERNAL_WORK`。
2. 员工按 `skillRef` 和所需能力选择 [`profiles/`](profiles/) 中的场景配置。任务携带冻结配置时，按其中固定的技能、工具清单和结果类型执行。技能来源版本见[版本记录](skills/VERSION)。
3. 员工准备工作区、已冻结的输入和技能，在执行期间续租。目标讨论使用独立空目录并禁用工作区工具。待用的任务资料可通过上下文工具检索和分页读取，资料本身不增加工具权限。
4. 员工校验并提交报告、判定或交付。`REPORT` 和 `DELIVERY` 可明确报告受阻或未完成，结果为 `REPAIR_REQUIRED`。`VERDICT` 任务按场景契约提交判定。

验证与集成验证使用不同的能力匹配，即使它们引用同一个技能。模型重复读取保护、历史摘要和运行中补充的适用条件见[工作台与上下文说明](docs/WORKER-GUIDE.md#workbench)。受控任务提问后的继续执行需保留原工作区和检查点存储，详见[正式提问与检查点](docs/WORKER-GUIDE.md#formal-questions)。

## 四、源码与验证

| 路径 | 职责 |
| --- | --- |
| [`process_worker.py`](process_worker.py)、[`managed_worker.py`](managed_worker.py) | 手动启动和平台托管启动。 |
| [`aiw_worker/worker/`](aiw_worker/worker/) | 注册、领任务、续租和提交结果。 |
| [`aiw_worker/models/`](aiw_worker/models/) | Codex 与 API 适配、模型凭据使用和输入处理。 |
| [`aiw_worker/runs/`](aiw_worker/runs/) | 运行协议、上下文和完成校验。 |
| [`aiw_worker/workspace/`](aiw_worker/workspace/) | 工作区、技能文件和任务资料。 |
| [`aiw_worker/tools/`](aiw_worker/tools/) | 受控工具调度和宿主操作。 |
| [`aiw_model/`](aiw_model/) | 员工和控制平面共用的 Codex 通信、图片校验和进程管理代码。构建时会把所需模块复制到 JAR。 |

<a id="tests"></a>

安装依赖后，在仓库根目录用员工虚拟环境的 Python 发现测试。`-t` 指定测试包的导入根目录。

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s test -t .
```

Linux 或 WSL 下将解释器换成 `./.venv/bin/python`。开发阅读顺序和窄范围测试入口见[开发接手指南](docs/GETTING-STARTED.md)。测试和编译结果不能代替真实模型、进程终止及工具权限的联调结果。

## 五、维护与迁移

| 现象 | 先检查什么 |
| --- | --- |
| 员工没有注册 | 控制平面地址、员工令牌、虚拟环境依赖和模型后端认证。 |
| 员工在线但未领到任务 | 任务所需能力、模型配置、执行保护和运行配置指纹是否匹配。 |
| Windows 下找不到 Codex | 检查 npm 启动包装是否带有本机二进制，必要时用 `AIW_CODEX_PATH` 指向已安装的 `codex.exe`。 |
| 取消后工作区仍被占用 | 检查租约、停止确认以及模型和工具进程是否退出。结果未知时保留现场，供后续核对。 |

从专用角色迁移时，先排空旧实例。清除启动环境里的 `AIW_PROCESS_ROLE`，改用 `process_worker.py`。默认只登记软件工程相关角色；需要处理原生通用 Workflow 时，明确设置 `AIW_WORKER_SCOPE=workflow`。如手动启动的旧环境仍设置了 `AIW_CODEX_SANDBOX=read-only` 或 `workspace-write`，清除该变量即可使用新的默认模式。使用 `codex-sdk` 的旧配置需更新到支持的后端。已冻结的任务不会自动改写，要求原运行配置指纹的执行仍需匹配的旧实例接续。

部署约束和协议细节见[员工公共执行契约](docs/WORKER-GUIDE.md#runtime-contract)及[任务准备与工作方法](docs/WORKER-GUIDE.md#execution-configuration)。
