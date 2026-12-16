import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, writeFile, readFile, symlink, link, mkdir, rm, realpath } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { budget, validateConfig, safePath, readPage, readBounded, writeNew, skillIndex, localTools, traceFile, type Config } from '../src/agent.ts';
const c: Config = { provider: 'openai', model: 'test', thinking: 'off', workspace: '.', skills: [], tools: [], max_calls: 3, max_tokens: 100, max_tools: 2, max_context_bytes: 1000, timeout_ms: 1000, trace_dir: '.', trace_content: false };
async function temp(t: any) { const p = await realpath(await mkdtemp(join(tmpdir(), 'aiw-ts-'))); t.after(() => rm(p, { recursive: true, force: true })); return p; }
test('configuration rejects invalid provider, model, limits', () => { validateConfig(c); for (const bad of [{ provider: 'x' }, { model: '' }, { max_calls: 0 }, { max_tokens: -1 }, { max_tools: 1.5 }])
    assert.throws(() => validateConfig({ ...c, ...bad })); });
test('model and token budgets stop further work', () => { const b = budget(c); b.request({}); b.response({ totalTokens: 80 }); b.checkTool(); b.request({}); b.response({ totalTokens: 20 }); assert.equal(b.usage.tokens, 100); assert.throws(() => b.checkTool(), /budget/); assert.throws(() => b.request({}), /budget/); });
test('unknown or exceeded usage fails closed', () => { for (const usage of [{}, { totalTokens: -1 }, { totalTokens: 101 }]) {
    const b = budget(c);
    b.request({});
    b.response(usage);
    assert.ok(b.failure);
    assert.throws(() => b.request({}));
} });
test('tool count, turn count and input size are enforced', () => { let b = budget(c); b.request({}); b.checkTool(); b.checkTool(); assert.throws(() => b.checkTool()); b = budget(c); for (let i = 0; i < 3; i++) {
    b.request({});
    b.response({ totalTokens: 1 });
} assert.throws(() => b.request({})); b = budget(c); assert.throws(() => b.request('x'.repeat(1001))); });
test('workspace path escapes and protocol metadata denied', async (t) => { const root = await temp(t); await mkdir(join(root, '.ai')); await symlink(tmpdir(), join(root, 'escape'), process.platform === 'win32' ? 'junction' : 'dir'); for (const p of ['../x', '/etc/passwd', '.ai/x', '.git/config', 'escape/foo', 'x\\y', 'x:foo', 'a/../b', 'CON', 'a.'])
    await assert.rejects(safePath(root, p, { missing: true })); assert.equal(await safePath(root, '.'), root); });
test('new files only; no overwrite or hardlink reads', async (t) => { const root = await temp(t); await writeNew(root, 'x.txt', 'hello'); await assert.rejects(writeNew(root, 'x.txt', 'oops')); assert.equal((await readBounded(join(root, 'x.txt'), 10)).toString(), 'hello'); await link(join(root, 'x.txt'), join(root, 'hard')); await assert.rejects(readPage(join(root, 'hard'), 0)); });
test('file symlinks cannot be read', async t => {
    const root = await temp(t);
    await writeFile(join(root, 'actual.txt'), 'example');
    try {
        await symlink(join(root, 'actual.txt'), join(root, 'sym'), 'file');
    } catch (error) {
        if (process.platform === 'win32' && (error as NodeJS.ErrnoException).code === 'EPERM') {
            t.skip('This Windows account cannot create file symlinks');
            return;
        }
        throw error;
    }
    await assert.rejects(safePath(root, 'sym'));
});
test('UTF-8 page does not split code point', async (t) => { const root = await temp(t); const full = 'a'.repeat(32767) + '日本語'; const path = join(root, 'x'); await writeFile(path, full); const a = await readPage(path, 0); assert.equal(a.nextOffset, 32767); const b = await readPage(path, a.nextOffset); assert.equal(a.text + b.text, full); assert.equal(b.complete, true); await assert.rejects(readPage(path, 32768)); });
test('only selected Skills and selected tools are available', async (t) => { const root = await temp(t); await mkdir(join(root, 'alpha')); await writeFile(join(root, 'alpha', 'SKILL.md'), 'test'); const skills = await skillIndex(root, ['alpha']); const tools = await localTools(root, ['skill', 'read'], root, skills); assert.deepEqual(tools.map(t => t.name), ['read', 'skill']); const skill = tools.find(t => t.name === 'skill')!; await assert.rejects(skill.execute('1', { name: 'beta', path: 'SKILL.md', offset: 0 })); const result = await skill.execute('2', { name: 'alpha', path: 'SKILL.md', offset: 0 }); assert.match(result.content[0].text, /test/); });
test('trace content is opt-in and output is exclusive', async (t) => { const root = await temp(t); const a = await traceFile(root, 'a', false); await a.record('event', { size: 2 }, 'sensitive'); assert.doesNotMatch(await readFile(a.path, 'utf8'), /sensitive/); await assert.rejects(traceFile(root, 'a', true)); const b = await traceFile(root, 'b', true); await b.record('event', {}, 'visible'); assert.match(await readFile(b.path, 'utf8'), /visible/); });
