# AIWDE General Agent 0.3 — TypeScript integration preview

A TypeScript Worker for AIWDE. OpenAI and DeepSeek use the Pi agent loop. The optional Codex backend delegates a single text turn to the sibling Coding Agent's Python App Server adapter. Skills are copied unchanged from employee.zip.

## Run

Requires Node.js >=22.19.0. Set the provider and model in this directory's `.env` or in the launch environment. Pick a model ID in the installed Pi catalog.

```sh
npm install --ignore-scripts
npm test
npm start -- run --provider openai --model "$MODEL" --workspace ./workspace "Summarize the files."
```

Create the workspace first. For DeepSeek use `--provider deepseek` and `DEEPSEEK_API_KEY`. `--skill research` and `--knowledge ./notes.md` can be repeated. Read/list tools are the default. `--allow-write` enables creation of NEW files only (no overwrite or shell). `--no-tools` disables tools. `--help` lists options. `config.toml` provides defaults; `--config config.local.toml` selects another TOML. Paths in configuration are relative to launch cwd. `[[mcp]]` in config enables explicitly allowlisted tools from a trusted local stdio server; do not configure untrusted commands. No direct remote MCP transport or arbitrary shell tool in this preview.

## AIWDE integration (preview; apply the accompanying Plane patch)

On first setup, copy [`.env.example`](.env.example) to `.env` and fill in the provider's API key. Edit an existing `.env` in place. For the supplied DeepSeek example, use `DEEPSEEK_API_KEY`. The Coding Agent and the General Agent each need a unique Worker ID and their own configuration.

```powershell
if (!(Test-Path .env)) { Copy-Item .env.example .env }
# Edit .env, then start.
.\run.ps1
```

Linux or WSL:

```sh
cp -n .env.example .env
# Edit .env, then start.
bash ./run.sh
```

The launchers and `npm start -- worker` read `.env` in the project directory. Command-line model and provider options take priority, followed by existing environment variables, `.env`, and TOML settings. For OpenAI, set `AIW_PI_PROVIDER=openai`, `AIW_PI_MODEL`, and `OPENAI_API_KEY`. Quote values containing spaces or `#`. Keep credentials in the local `.env` or your launch environment. If the Plane requires a Worker token, use the credential issued for this Worker.

### Codex App Server with ChatGPT login

Run `codex login status` under the same OS user as the Worker. Use `codex login` if the account is not logged in through ChatGPT. Keep the sibling `coding-agent` directory available. The bridge needs Python 3.11 or later and uses the Coding Agent's virtual environment if present, or Python on PATH. Set `AIW_CODEX_PYTHON` or `AIW_CODEX_PATH` to select a different installed executable. It disables MCP servers from the local Codex configuration for the Worker process and checks the effective configuration before starting a text session.

```powershell
.\run.ps1 --provider codex
```

Set `AIW_PI_PROVIDER=codex` in `.env` to make it the default. The Worker checks the ChatGPT login and the text-only thread policy before registering as `pi-core:codex:task`. Codex supplies the defaults for model and reasoning. Override them with `AIW_CODEX_MODEL` and `AIW_CODEX_THINKING`, or pass `--model` for the model. The bridge uses the standard Codex tier. Usage counts against the account's Codex allowance. If the Plane enforces an AI profile policy for external work, approve a profile with runtime `pi-core` and provider `codex`.

For Goal Discussion, the Plane can route text requests to any eligible discussion Worker, including this one. Codex receives text, including selected Skill entry points and supplied references, and returns a text report. It runs in an ephemeral session and exposes no tools, images or workspace access through the Worker. The input byte limit and attempt timeout apply. The Pi token budget does not apply because this bridge does not report token usage to the Worker.

Registers as `pi-core:<provider>:task`, with one active task. Set Plane Spring property `aiwde.plans.execution-store-id` to the same value as `AIW_HANDOFF_STORE_ID` on all Workers; the General Agent must see the Plane task locations at exactly the same absolute paths. The allowed workspace must contain those locations. Goal Discussion routes new requests by Worker capability and approved AI profiles. For explicit general report tasks add general-agent-v1 to required capabilities. Uses existing register, heartbeat, claim, start, complete, fail, stop-acknowledgement, drain and offline endpoints under `/api/r1/worker-protocol/v1`. Supports unguarded `general-work` and `goal-discussion` EXTERNAL_WORK, verified Skill bundle files including Plane-selected extra member Skills, task materials, upstream report hashes, and task-granted shared HTTP lookups. Requires pre-existing task locations under the configured workspace root. No Git delivery, remote workspace writes, flexible plans, execution guard, workflow inputs, checkpoint resume, managed credentials, image inputs or native run channels. Those capabilities are not advertised; incompatible assignments fail before model execution. Model-only discussion cannot invoke shared tools. AIWDE Java integration must be validated before deployment. Local MCP is not exposed to remote tasks. Worker raw-content tracing is disabled.

## Policy and trace

Default: 40 model requests, 100 tool executions, 200,000 reported tokens, 1 MiB request context and 15-minute attempt timeout. Reported token usage is checked after each response, so a final request can exceed the budget. No automatic compaction or persistent conversation. The runtime stops rather than guessing on missing usage, lost lease or uncertain shared-tool effects; it does not retry an unknown completion receipt. Workspace locks and immutable handoffs follow the original directory contract. Stale locks are not automatically reclaimed; inspect ownership and confirm the previous process is stopped before an administrator removes one. Coding Agent is a separately deployed project. Use its workflow scope for native/guarded workflows.

Trace directory defaults to `~/.aiw-general/trace`; keep it outside the workspace. Metadata-only JSONL by default, `--trace-content` explicitly enables sensitive raw provider payload, prompt and tool data in standalone mode. This does not expose the model's hidden internal reasoning. Use a dedicated OS user / VM and trusted workspace and Skill assets. File checks are not a process sandbox and do not defend against concurrent hostile filesystem mutations. MCP servers execute with their OS user's authority and may inherit SDK default OS environment; use trusted servers and external isolation. Cancellation uses AbortSignal and Pi's abort; MCP client cleanup does not guarantee termination of arbitrary grandchildren.

## Dependencies and verification

`pi-agent-core` executes the Agent Loop; `pi-ai` supplies OpenAI and DeepSeek adapters. `@modelcontextprotocol/sdk` (pinned v1 line) handles MCP protocol and subprocess lifecycle; `zod` satisfies its peer dependency. `@iarna/toml` reads the existing TOML configuration/profile format. Node built-ins handle files, HTTP, events, hashes and tests. Direct dependencies are pinned. The build environment could not resolve registry.npmjs.org (EAI_AGAIN), so no genuine package-lock.json or node_modules was generated. After installing, commit the generated package-lock.json, then use npm ci for subsequent installs.

Verification for this integration edition is reported in the accompanying integration notes. Real Pi provider calls, SDK type-check, MCP server integration and actual Java controller integration were NOT executed. Node 22.16.0 is below Pi's supported version; use >=22.19.0 for real execution. This is a source preview, not production-ready or a measured performance improvement. First validate local model/tool calls, then the test controller.
