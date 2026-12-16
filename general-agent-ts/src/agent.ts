import { createHash } from 'node:crypto';
import { constants } from 'node:fs';
import { lstat, realpath, open, readdir, mkdir, appendFile } from 'node:fs/promises';
import { relative, isAbsolute, join, sep } from 'node:path';
import { codexText } from './codex.ts';
export type Tool = {
    name: string;
    label: string;
    description: string;
    parameters: Record<string, unknown>;
    execute: (id: string, args: any, signal?: AbortSignal) => Promise<any>;
};
export type Config = {
    provider: string;
    model: string;
    thinking: string;
    workspace: string;
    skills: string[];
    tools: string[];
    max_tokens: number;
    max_calls: number;
    max_tools: number;
    max_context_bytes: number;
    timeout_ms: number;
    trace_dir: string;
    trace_content: boolean;
    mcp?: any[];
};
export const sha = (v: string | Buffer) => createHash('sha256').update(v).digest('hex');
export const bytes = (v: unknown) => Buffer.byteLength(JSON.stringify(v));
export const text = (v: unknown) => ({ content: [{ type: 'text', text: typeof v === 'string' ? v : JSON.stringify(v) }], details: {} });
export const sleep = (ms: number) => new Promise<void>(r => setTimeout(r, ms));
const strictUtf8 = new TextDecoder('utf-8', { fatal: true });
const PAGE = 32768;
const nameOk = (s: unknown) => typeof s === 'string' && /^[A-Za-z0-9][A-Za-z0-9._-]{0,95}$/.test(s);
const schema = (properties: Record<string, unknown>, required = Object.keys(properties)) => ({ type: 'object', properties, required, additionalProperties: false });
const str = { type: 'string' };
export function inside(root: string, path: string) {
    const rel = relative(root, path);
    return rel === '' || (!isAbsolute(rel) && rel !== '..' && !rel.startsWith('..' + sep));
}
// A trusted, isolated workspace is required. These checks are not an OS sandbox.
export async function safePath(root: string, name: string, opts: {
    missing?: boolean;
    internal?: boolean;
} = {}) {
    if (typeof name !== 'string' || !name || isAbsolute(name) || /[\\:\0]/.test(name))
        throw Error('Expected a relative workspace path');
    if (name === '.')
        return root;
    const parts = name.split('/');
    if (parts.some(p => !p || p === '.' || p === '..' || /[\x00-\x1f<>|?*]/.test(p) || /[. ]$/.test(p) || /^(con|prn|aux|nul|com[0-9]|lpt[0-9])(?:\..*)?$/i.test(p) || (!opts.internal && ['.ai', '.git'].includes(p.toLowerCase()))))
        throw Error('Path is outside the allowed workspace');
    let path = root;
    for (const [i, p] of parts.entries()) {
        path = join(path, p);
        try {
            const st = await lstat(path);
            if (st.isSymbolicLink() || (i < parts.length - 1 && !st.isDirectory()))
                throw Error('Symbolic links or non-directory parents are not allowed');
            if (!inside(root, await realpath(path)))
                throw Error('Path escapes workspace');
        }
        catch (e: any) {
            if (!(e.code === 'ENOENT' && opts.missing && i === parts.length - 1))
                throw e;
        }
    }
    return path;
}
export async function readBounded(path: string, limit: number, offset = 0) {
    const f = await open(path, constants.O_RDONLY | (constants.O_NOFOLLOW ?? 0) | (constants.O_NONBLOCK ?? 0));
    try {
        const s = await f.stat();
        if (!s.isFile() || s.nlink !== 1)
            throw Error('Expected a regular, non-hardlinked file');
        if (s.size - offset > limit)
            throw Error(`File exceeds ${limit} byte limit`);
        const b = Buffer.alloc(limit + 1);
        const { bytesRead } = await f.read(b, 0, b.length, offset);
        if (bytesRead > limit)
            throw Error('File exceeds byte limit');
        return b.subarray(0, bytesRead);
    }
    finally {
        await f.close();
    }
}
export async function readPage(path: string, offset: number) {
    if (!Number.isSafeInteger(offset) || offset < 0)
        throw Error('Invalid byte offset');
    const f = await open(path, constants.O_RDONLY | (constants.O_NOFOLLOW ?? 0) | (constants.O_NONBLOCK ?? 0));
    try {
        const s = await f.stat();
        if (!s.isFile() || s.nlink !== 1 || offset > s.size)
            throw Error('Expected a regular file and valid offset');
        const b = Buffer.alloc(PAGE);
        const { bytesRead } = await f.read(b, 0, b.length, offset);
        // Byte-based paging avoids cutting UTF-8 code points at a page boundary.
        let end = bytesRead;
        let value = '';
        for (;;) {
            try {
                value = strictUtf8.decode(b.subarray(0, end));
                break;
            }
            catch {
                if (end === 0 || bytesRead - end >= 3 || offset + bytesRead >= s.size)
                    throw Error('Not UTF-8 text or invalid offset');
                end--;
            }
        }
        return { text: value, nextOffset: offset + end, complete: offset + end >= s.size };
    }
    finally {
        await f.close();
    }
}
export async function writeNew(root: string, name: string, content: string) {
    if (typeof content !== 'string' || Buffer.byteLength(content) > 131072)
        throw Error('Write exceeds 128 KiB');
    const path = await safePath(root, name, { missing: true });
    const f = await open(path, 'wx', 0o600); // Never overwrite existing files, links or hardlinks.
    try {
        await f.writeFile(content, 'utf8');
    }
    finally {
        await f.close();
    }
    return { path: name, bytes: Buffer.byteLength(content) };
}
export async function skillIndex(root: string, names: string[]) {
    const selected = new Map<string, string>();
    for (const n of names) {
        if (!nameOk(n) || n === '.' || n === '..')
            throw Error('Invalid Skill name');
        const path = await safePath(root, `${n}/SKILL.md`);
        selected.set(n, strictUtf8.decode(await readBounded(path, 131072)));
    }
    return selected;
}
export function tool(name: string, description: string, parameters: Record<string, unknown>, execute: Tool['execute']): Tool {
    return { name, label: name, description, parameters, execute };
}
export async function localTools(root: string, names: string[], skillsRoot: string, skills: Map<string, string>): Promise<Tool[]> {
    const all = [
        tool('list', 'List immediate workspace entries; use path . for root.', schema({ path: str }), async (_, a) => {
            const entries = await readdir(await safePath(root, a.path), { withFileTypes: true });
            return text(entries.filter(e => !['.ai', '.git'].includes(e.name.toLowerCase()) && !e.isSymbolicLink()).slice(0, 500).map(e => ({ name: e.name, dir: e.isDirectory() })));
        }),
        tool('read', 'Read a UTF-8 workspace file by byte offset. Start at 0 and follow nextOffset.', schema({ path: str, offset: { type: 'integer', minimum: 0 } }), async (_, a) => text(await readPage(await safePath(root, a.path), a.offset))),
        tool('write', 'Create a NEW UTF-8 file in an existing workspace directory; never overwrite.', schema({ path: str, content: str }), async (_, a) => text(await writeNew(root, a.path, a.content))),
        tool('skill', 'Read a selected Skill file by byte offset. Only explicitly selected Skill directories are available.', schema({ name: str, path: str, offset: { type: 'integer', minimum: 0 } }), async (_, a) => {
            if (!skills.has(a.name) || !/^(SKILL\.md|(?:references|agents)\/[A-Za-z0-9._/-]+)$/.test(a.path))
                throw Error('Skill file not authorized');
            return text(await readPage(await safePath(skillsRoot, `${a.name}/${a.path}`), a.offset));
        })
    ];
    if (names.some(n => !all.some(t => t.name === n)) || new Set(names).size !== names.length)
        throw Error('Invalid or duplicate local tool name');
    return all.filter(t => names.includes(t.name));
}
// Only operator-configured, allowlisted local MCP tools. Never execute a task-provided command.
export async function connectMcp(servers: any[], signal: AbortSignal, root: string) {
    const tools: Tool[] = [], clients: any[] = [];
    const close = async () => { const failures = await Promise.allSettled(clients.map(c => c.close())); if (failures.some(r => r.status === 'rejected'))
        throw Error('MCP cleanup failed'); };
    if (!servers.length)
        return { tools, close };
    const { Client } = await import('@modelcontextprotocol/sdk/client/index.js');
    const { StdioClientTransport } = await import('@modelcontextprotocol/sdk/client/stdio.js');
    try {
        for (const s of servers) {
            signal.throwIfAborted();
            if (!nameOk(s.name) || !isAbsolute(s.command) || !Array.isArray(s.tools) || !s.tools.length || s.tools.some((t: any) => typeof t !== 'string') || (s.args && (!Array.isArray(s.args) || s.args.some((a: any) => typeof a !== 'string'))))
                throw Error('MCP requires trusted absolute command and explicit tools');
            const c = new Client({ name: 'aiwde-general-agent', version: '0.2.0' });
            clients.push(c);
            // Do not explicitly pass provider keys or worker credentials. SDK default OS environment may be inherited. Run only trusted servers.
            const env = Object.fromEntries(['PATH', 'SystemRoot', 'WINDIR', 'TMP', 'TEMP', 'TMPDIR', 'LANG'].filter(k => process.env[k]).map(k => [k, process.env[k]!]));
            const transport = new StdioClientTransport({ command: s.command, args: s.args ?? [], env, cwd: root, stderr: 'inherit' });
            await c.connect(transport, { signal, timeout: 15000 });
            const found = new Map();
            let cursor: string | undefined;
            for (let page = 0;; page++) {
                if (page >= 20)
                    throw Error('MCP tool catalog too large');
                const r = await c.listTools({ cursor }, { signal, timeout: 15000 });
                for (const t of r.tools)
                    found.set(t.name, t);
                cursor = r.nextCursor;
                if (!cursor)
                    break;
            }
            for (const n of s.tools) {
                const t = found.get(n);
                const name = `mcp_${s.name}_${n}`;
                if (!t || !/^[A-Za-z_][A-Za-z0-9_-]{0,63}$/.test(name))
                    throw Error('Invalid or unavailable MCP tool: ' + name);
                tools.push(tool(name, t.description ?? n, t.inputSchema, async (_, args, stop) => {
                    const r = await c.callTool({ name: n, arguments: args }, undefined, { signal: stop ?? signal, timeout: 60000 });
                    if (r.isError)
                        throw Error('MCP tool failed: ' + n);
                    if (bytes(r) > 131072)
                        throw Error('MCP response too large');
                    return text(r);
                }));
            }
        }
        return { tools, close };
    }
    catch (e) {
        await close();
        throw e;
    }
}
export function validateConfig(c: Config) {
    if (!['openai', 'deepseek', 'codex'].includes(c.provider))
        throw Error('Set --provider or AIW_PI_PROVIDER to openai, deepseek or codex');
    if (typeof c.model !== 'string' || (c.provider !== 'codex' && !c.model.trim()))
        throw Error('Set a model with --model or AIW_PI_MODEL');
    if (!['off', 'minimal', 'low', 'medium', 'high', 'xhigh', 'max'].includes(c.thinking))
        throw Error('Invalid thinking level. Check AIW_PI_THINKING or the thinking setting in config.toml');
    if (c.provider === 'codex' && c.thinking === 'max')
        throw Error('Codex does not support thinking level max; use xhigh or the default');
    for (const [name, max] of Object.entries({ max_tokens: 100000000, max_calls: 1000, max_tools: 10000, max_context_bytes: 4194304, timeout_ms: 86400000 })) {
        const v = (c as any)[name];
        if (!Number.isSafeInteger(v) || v < 1 || v > max)
            throw Error('Invalid limit: ' + name);
    }
    for (const key of ['tools', 'skills'] as const)
        if (!Array.isArray(c[key]) || c[key].some(s => typeof s !== 'string'))
            throw Error('Invalid ' + key);
    if (typeof c.trace_content !== 'boolean' || (c.mcp !== undefined && !Array.isArray(c.mcp)))
        throw Error('Invalid trace or MCP settings');
}
export function budget(c: Config) {
    let calls = 0, tools = 0, tokens = 0, failure = '';
    const deny = (reason: string) => failure ||= reason;
    const fail = (reason: string): never => { throw Error(deny(reason)); };
    return {
        get failure() { return failure; }, get usage() { return { calls, tools, tokens }; },
        request(context: unknown) { if (failure)
            fail(failure); if (calls >= c.max_calls || tokens >= c.max_tokens)
            fail('Model budget exhausted'); if (bytes(context) > c.max_context_bytes)
            fail('Context byte budget exceeded'); calls++; },
        response(usage: any) { const n = usage?.totalTokens; if (!Number.isSafeInteger(n) || n < 0) {
            failure ||= 'Model usage unavailable';
            return;
        } tokens += n; if (tokens > c.max_tokens)
            failure ||= 'Token budget exceeded'; },
        checkTool() { if (failure || calls >= c.max_calls || tokens >= c.max_tokens || tools >= c.max_tools)
            fail(failure || 'Tool or model budget exhausted'); tools++; },
        fail, deny,
    };
}
export async function traceFile(directory: string, id: string, content: boolean) {
    await mkdir(directory, { recursive: true, mode: 0o700 });
    if (await realpath(directory) !== directory)
        throw Error('Trace directory must be a canonical path');
    let recorded = 0;
    const path = join(directory, sha(id) + '.jsonl');
    const f = await open(path, 'wx', 0o600);
    await f.close();
    return { path, record: async (event: string, metadata: Record<string, unknown> = {}, raw?: unknown) => {
            const line = JSON.stringify({ time: new Date().toISOString(), event, ...metadata, ...(content && raw !== undefined ? { raw } : {}) }) + '\n';
            recorded += Buffer.byteLength(line);
            if (recorded > 16 * 1024 * 1024)
                throw Error('Trace capacity exceeded');
            await appendFile(path, line, 'utf8');
        } };
}
export type Trace = Awaited<ReturnType<typeof traceFile>>;
export async function resolveModel(c: Config) {
    validateConfig(c);
    const keyName = c.provider === 'openai' ? 'OPENAI_API_KEY' : 'DEEPSEEK_API_KEY';
    const apiKey = process.env[keyName];
    if (!apiKey?.trim())
        throw Error('Set '+keyName+' for the selected model provider');
    const { createModels } = await import('@earendil-works/pi-ai/models');
    const models = createModels();
    if (c.provider === 'openai')
        models.setProvider((await import('@earendil-works/pi-ai/providers/openai')).openaiProvider());
    else
        models.setProvider((await import('@earendil-works/pi-ai/providers/deepseek')).deepseekProvider());
    const model = models.getModel(c.provider, c.model);
    if (!model)
        throw Error('Model not found in Pi registry: ' + c.provider + '/' + c.model);
    return { models, model, apiKey };
}
// Main execution flow: Pi owns the loop; this file owns only the task's actual policy.
export async function runAgent(c: Config, prompt: string, instruction: string, tools: Tool[], signal: AbortSignal, trace: Trace) {
    validateConfig(c);
    signal.throwIfAborted();
    if (c.provider === 'codex') {
        const input = instruction + '\n\n' + prompt;
        if (tools.length || Buffer.byteLength(input) > c.max_context_bytes)
            throw Error('Codex requires a text-only task within the configured input limit');
        await trace.record('task.started', { provider: c.provider, model: c.model || 'default', tools: [], bytes: Buffer.byteLength(input) }, { instruction, prompt });
        const result = await codexText(c, input, signal);
        await trace.record('task.completed', { bytes: Buffer.byteLength(result), usageKnown: false });
        return result;
    }
    const { Agent } = await import('@earendil-works/pi-agent-core');
    const { models, model, apiKey } = await resolveModel(c);
    if (new Set(tools.map(t => t.name)).size !== tools.length)
        throw Error('Duplicate tool names');
    const b = budget(c);
    let last: any, traceError: unknown;
    const record = async (event: string, meta: Record<string, unknown>, raw?: unknown) => { try {
        await trace.record(event, meta, raw);
    }
    catch (e) {
        traceError = e;
        throw e;
    } };
    const agent = new Agent({
        initialState: { systemPrompt: instruction, model, thinkingLevel: c.thinking, tools: tools.map(t => ({ ...t, executionMode: 'sequential', execute: async (id: string, args: unknown, stop?: AbortSignal) => {
                    signal.throwIfAborted();
                    stop?.throwIfAborted();
                    if (traceError)
                        throw traceError;
                    b.checkTool();
                    await record('tool.request', { name: t.name, id, bytes: bytes(args), sha256: sha(JSON.stringify(args)) }, args);
                    try {
                        const result = await t.execute(id, args, stop ? AbortSignal.any([stop, signal]) : signal);
                        if (bytes(result) > 131072)
                            throw Error('Tool result too large');
                        await record('tool.result', { name: t.name, id, bytes: bytes(result) }, result);
                        return result;
                    }
                    catch (e) {
                        await record('tool.failed', { name: t.name, id });
                        if (t.name.startsWith('mcp_'))
                            b.deny('MCP tool failed; no automatic retry of possible side effects');
                        throw e;
                    }
                } })) },
        toolExecution: 'sequential',
        streamFn: (m: any, context: any, options: any) => {
            signal.throwIfAborted();
            if (traceError)
                throw traceError;
            b.request(context);
            return models.streamSimple(m, context, { ...options, apiKey, signal: options?.signal ? AbortSignal.any([options.signal, signal]) : signal,
                onPayload: async (payload: unknown, ...rest: any[]) => { if (bytes(payload) > c.max_context_bytes)
                    b.fail('Provider payload too large'); await record('model.payload', { bytes: bytes(payload), sha256: sha(JSON.stringify(payload)), ...b.usage }, payload); return options?.onPayload?.(payload, ...rest); } });
        },
        beforeToolCall: async () => { if (signal.aborted || traceError || b.failure || b.usage.calls >= c.max_calls || b.usage.tokens >= c.max_tokens || b.usage.tools >= c.max_tools) {
            return { block: true, reason: b.deny('Execution budget or cancellation'), terminate: true };
        } },
    } as any);
    const abort = () => agent.abort();
    signal.addEventListener('abort', abort, { once: true });
    const unsubscribe = agent.subscribe(async (e: any) => {
        if (e.type === 'message_end' && e.message?.role === 'assistant') {
            last = e.message;
            if (!['error', 'aborted'].includes(last.stopReason))
                b.response(last.usage);
            // Assistant response trace includes visible text and tool calls, not reasoning blocks. Optional raw provider payloads may include earlier context.
            await record('model.response', { stopReason: last.stopReason, ...b.usage }, last.content?.filter((x: any) => x.type === 'text' || x.type === 'toolCall'));
        }
        else if (e.type === 'turn_start')
            await record('model.request', b.usage);
    });
    try {
        await record('task.started', { provider: c.provider, model: c.model, tools: tools.map(t => t.name), bytes: bytes([instruction, prompt]) }, { instruction, prompt });
        signal.throwIfAborted();
        await agent.prompt(prompt);
        signal.throwIfAborted();
        if (traceError)
            throw traceError;
        if (b.failure)
            throw Error(b.failure);
        if (last?.stopReason !== 'stop')
            throw Error('Model did not finish normally: ' + (last?.stopReason ?? 'no response'));
        const result = last.content.filter((x: any) => x.type === 'text').map((x: any) => x.text).join('\n').trim();
        if (!result || Buffer.byteLength(result) > 131072)
            throw Error('Missing or oversized final report');
        await record('task.result', b.usage, result);
        return result;
    }
    finally {
        unsubscribe();
        signal.removeEventListener('abort', abort);
    }
}
