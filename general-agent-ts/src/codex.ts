import { spawn } from 'node:child_process';
import { existsSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import type { Config } from './agent.ts';

export class CodexCleanupUnknown extends Error {}

const bridge = fileURLToPath(new URL('../../coding-agent/model_only_codex.py', import.meta.url));
const venv = fileURLToPath(new URL(process.platform === 'win32'
    ? '../../coding-agent/.venv/Scripts/python.exe' : '../../coding-agent/.venv/bin/python', import.meta.url));

export async function codexText(c: Config, prompt: string, signal: AbortSignal, checkOnly = false): Promise<string> {
    signal.throwIfAborted();
    if (!existsSync(bridge))
        throw Error('Codex requires the sibling coding-agent directory');
    const python = process.env.AIW_CODEX_PYTHON || (existsSync(venv) ? venv : process.platform === 'win32' ? 'python' : 'python3');
    const env = Object.fromEntries(Object.entries(process.env).filter(([key]) =>
        /^(PATH|PATHEXT|SYSTEMROOT|WINDIR|SYSTEMDRIVE|COMSPEC|USERPROFILE|HOMEDRIVE|HOMEPATH|HOME|APPDATA|LOCALAPPDATA|TEMP|TMP|TMPDIR|LANG|LC_.*|XDG_.*|CODEX_HOME|AIW_CODEX_PATH)$/i.test(key)));
    env.AIW_WORKER_MAX_INPUT_BYTES = String(c.max_context_bytes);
    env.AIW_AGENT_MAX_OUTPUT_CHARS = String(Math.min(c.max_context_bytes, 1024 * 1024));
    const request = JSON.stringify({ prompt, model: c.model, effort: c.thinking === 'off' ? null : c.thinking,
        timeoutMs: checkOnly ? Math.min(c.timeout_ms, 30000) : c.timeout_ms, checkOnly });
    return new Promise((resolve, reject) => {
        const child = spawn(python, ['-Es', bridge],
            { env, windowsHide: true, stdio: ['pipe', 'pipe', 'ignore'] });
        const cancel = () => child.stdin.end();
        signal.addEventListener('abort', cancel, { once: true });
        let output = '';
        let overflow = false;
        child.stdout.setEncoding('utf8').on('data', (part: string) => {
            if (overflow) return;
            output += part;
            if (output.length > 8 * 1024 * 1024) {
                overflow = true;
                cancel();
            }
        });
        child.stdin.on('error', () => { /* The close event handles a bridge that exits early. */ });
        child.once('error', () => reject(Error('Cannot start Python for Codex; check AIW_CODEX_PYTHON')));
        child.once('close', code => {
            signal.removeEventListener('abort', cancel);
            if (!child.pid) return;
            try {
                if (code !== 0 || overflow) throw new CodexCleanupUnknown('Codex bridge exited without confirming cleanup');
                let result;
                try { result = JSON.parse(output); }
                catch { throw new CodexCleanupUnknown('Invalid Codex bridge response'); }
                if (result?.cleanupUnknown === true) throw new CodexCleanupUnknown('Codex process cleanup could not be confirmed');
                signal.throwIfAborted();
                if (['CODEX_ACCOUNT_UNAVAILABLE', 'CODEX_CHATGPT_LOGIN_REQUIRED'].includes(result?.error))
                    throw Error('Log in to Codex with ChatGPT on this machine, then restart the Worker');
                if (result?.error === 'CODEX_GENERAL_AGENT_MCP_ENABLED')
                    throw Error('Disable MCP servers in the Codex configuration used by this Worker');
                if (typeof result?.error === 'string') throw Error(result.error);
                if (typeof result?.text !== 'string') throw new CodexCleanupUnknown('Invalid Codex bridge response');
                resolve(result.text);
            } catch (error) { reject(error); }
        });
        child.stdin.write(request + '\n');
        if (signal.aborted) cancel();
    });
}
