import test from 'node:test';
import assert from 'node:assert/strict';
import { createServer } from 'node:http';
import { mkdtemp, realpath, mkdir, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { planeClient, reportOf, frozenSkills, lockWorkspace, handoff, chooseProfile, executeClaim, supportsClaim, workerCapabilities } from '../src/worker.ts';
import { sha, type Config } from '../src/agent.ts';
const c: Config = { provider: 'openai', model: 'test', thinking: 'off', workspace: '.', skills: [], tools: [], max_calls: 3, max_tokens: 100, max_tools: 2, max_context_bytes: 10000, timeout_ms: 1000, trace_dir: '.', trace_content: false };
const task = { taskId: 't/1', attemptId: 'a1', leaseToken: 'secret', planId: 'p1', taskType: 'EXTERNAL_WORK', requiredCapabilities: ['general-work'], skillRef: 'general-work' };
test('Worker credentials are optional only on loopback', async t => {
    const server = createServer(async (req, res) => {
        assert.equal(req.headers.authorization, undefined);
        res.writeHead(204).end();
    });
    await new Promise<void>(r => server.listen(0, '127.0.0.1', r));
    t.after(() => new Promise<void>(r => server.close(() => r())));
    const address = server.address();
    assert.ok(address && typeof address !== 'string');
    const post = planeClient(`http://127.0.0.1:${address.port}`, '', 1000);
    assert.equal(await post('/workers/register'), null);
    assert.throws(() => planeClient('https://plane.example', '', 1000), /AIW_WORKER_TOKEN/);
});
async function temp(t: any) { const p = await realpath(await mkdtemp(join(tmpdir(), 'aiw-wire-'))); t.after(() => rm(p, { recursive: true, force: true })); return p; }
test('completion reports preserve contract and reject contradictory PASS', () => { assert.equal(reportOf('Result: REPAIR_REQUIRED\nMissing data').verdict, 'REPAIR_REQUIRED'); assert.equal(reportOf('{"completed":false}').verdict, 'REPAIR_REQUIRED'); assert.throws(() => reportOf('{"verdict":"PASS","completed":false}')); assert.equal(reportOf('Done\n<AIW_WORKER_EXPERIENCE>\n{"experience":"reuse this","skill_update":null}\n</AIW_WORKER_EXPERIENCE>').experience, 'reuse this'); });
function bundle() { const body = Buffer.from('example'); const file = { path: 'SKILL.md', size: body.length, sha256: sha(body), base64: body.toString('base64') }; const digest = sha(`${file.path}\t${file.size}\t${file.sha256}\n`); const ref = { ref: 'engineering-artifact-protocol', version: 'files-' + digest, source: 'platform-builtin', ownerId: '', repositoryRef: '', assetVersion: '1', assetDigest: 'a'.repeat(64), manifestDigest: digest }; return { ...task, skillFiles: { protocol: 'aiw.skill.files.v1', taskId: task.taskId, attemptId: task.attemptId, references: [ref], packages: [{ ...ref, protocol: 'aiw.skill.files.v1', files: [file] }] } }; }
test('frozen Skill manifest and file digests are verified', async () => { const t = bundle(), names = ['engineering-artifact-protocol']; const s = frozenSkills(t, names); assert.match(s.instruction, /example/); const r = await s.reader.execute('1', { ref: names[0], path: 'SKILL.md', offset: 0, limit: 2 }); assert.equal(JSON.parse(r.content[0].text).base64, Buffer.from('ex').toString('base64')); t.skillFiles.packages[0].files[0].base64 = 'bad'; assert.throws(() => frozenSkills(t, names)); });
test('frozen Skill traversal, wrong attempt and extra refs rejected', () => { const names = ['engineering-artifact-protocol']; for (const mutate of [(t: any) => t.skillFiles.packages[0].files[0].path = '../SKILL.md', (t: any) => t.skillFiles.attemptId = 'wrong', (t: any) => t.skillFiles.references[0].ref = 'other']) {
    const t = bundle();
    mutate(t);
    assert.throws(() => frozenSkills(t, names));
} });
test('immutable handoff uses original path, manifest and SHA fields', async (t) => { const root = await temp(t); const r = await handoff(root, root, task, reportOf('Report')); const raw = await readFile(join(root, r.manifest)); assert.equal(sha(raw), r.sha256); const m = JSON.parse(raw.toString()); assert.equal(m.protocol, 'aiw.handoff.v1'); assert.equal(m.planId, task.planId); assert.equal(m.reportSha256, sha('Report')); assert.equal(r.manifest, `.ai/handoffs/${sha(task.taskId)}/${sha(task.attemptId)}/manifest.json`); await assert.rejects(handoff(root, root, task, reportOf('replace'))); });
test('workspace admission lock excludes overlapping attempts and releases', async (t) => { const root = await temp(t); const release = await lockWorkspace(root, 'a', new AbortController().signal); await assert.rejects(lockWorkspace(root, 'b', AbortSignal.timeout(20))); await release(); const next = await lockWorkspace(root, 'b', new AbortController().signal); await next(); });
test('approved profile selection uses same runtime and provider', () => { const t = { aiGuidance: { version: 'v', allowedProfiles: [{ id: 'a', profile: { runtime: 'pi-core', provider: 'openai', model: 'm', effort: 'none' } }, { id: 'b', profile: { runtime: 'pi-core', provider: 'openai', model: 'm2', effort: 'high' } }], previous: { profileId: 'a', failureCategory: 'MODEL_ERROR' } } }; assert.equal(chooseProfile(t, c).start.profileId, 'b'); assert.throws(() => chooseProfile(t, { ...c, provider: 'deepseek' })); });
test('HTTP v1 requests preserve bearer, encoding, no-content and no redirects', async (t) => { const received: any[] = []; const server = createServer(async (req, res) => { let body = ''; for await (const chunk of req)
    body += chunk; received.push({ url: req.url, auth: req.headers.authorization, body }); if (req.url?.endsWith('/redirect')) {
    res.writeHead(302, { Location: '/not-allowed' });
    res.end();
}
else if (req.url?.endsWith('/claim')) {
    res.writeHead(204);
    res.end();
}
else {
    res.setHeader('Content-Type', 'application/json');
    res.end('{}');
} }); await new Promise<void>(r => server.listen(0, '127.0.0.1', r)); t.after(() => new Promise<void>(r => server.close(() => r()))); const addr = server.address() as any; const post = planeClient(`http://127.0.0.1:${addr.port}`, 'machine-token', 1000); assert.equal(await post('/tasks/claim', { workerId: 'w' }), null); await assert.rejects(post('/redirect')); assert.equal(received.length, 2); assert.equal(received[0].url, '/api/r1/worker-protocol/v1/tasks/claim'); assert.equal(received[0].auth, 'Bearer machine-token'); assert.equal(JSON.parse(received[0].body).workerId, 'w'); assert.throws(() => planeClient('http://example.org', 'token', 1000)); });
test('stopRequested is acknowledged without running a model', async () => { const calls: string[] = []; const post = async (path: string) => { calls.push(path); return path.endsWith('/heartbeat') ? { stopRequested: true } : {}; }; await executeClaim(post, task, 'w', c, ['general-work'], '.', '.', new AbortController().signal, 100, async () => { throw Error('must not run'); }); assert.deepEqual(calls, ['/tasks/t%2F1/start', '/tasks/t%2F1/heartbeat', '/tasks/t%2F1/stop-acknowledgement']); });
test('lease loss never posts failure or completion', async () => { const calls: string[] = []; const post = async (path: string) => { calls.push(path); if (path.endsWith('/heartbeat'))
    throw Error('lost'); return {}; }; await assert.rejects(executeClaim(post, task, 'w', c, ['general-work'], '.', '.', new AbortController().signal, 100, async () => { throw Error('must not run'); })); assert.deepEqual(calls, ['/tasks/t%2F1/start', '/tasks/t%2F1/heartbeat']); });
test('unsupported claims fail without model calls', async () => { const calls: string[] = []; const post = async (path: string) => { calls.push(path); return path.endsWith('/heartbeat') ? { stopRequested: false } : {}; }; await executeClaim(post, { ...task, requiredCapabilities: ['execution-guard-v1'] }, 'w', c, ['general-work'], '.', '.', new AbortController().signal, 100, async () => { throw Error('must not run'); }); assert.deepEqual(calls, ['/tasks/t%2F1/start', '/tasks/t%2F1/heartbeat', '/tasks/t%2F1/fail']); });
test('claim to handoff and complete with fake model; requires actual TOML package', async (t) => { try {
    await import('@iarna/toml');
}
catch {
    t.skip('npm dependencies unavailable');
    return;
} const root = await temp(t), work = join(root, 'work'), trace = join(root, 'trace'); await mkdir(work); const calls: any[] = []; const post = async (path: string, payload?: any) => { calls.push({ path, payload }); return path.endsWith('/heartbeat') ? { stopRequested: false } : {}; }; await executeClaim(post, { ...task, location: work }, 'w', { ...c, trace_dir: trace }, ['general-work'], work, fileURLToPath(new URL('..', import.meta.url)), new AbortController().signal, 100, async () => 'Report'); const complete = calls.find(r => r.path.endsWith('/complete')); assert.ok(complete); assert.equal(complete.payload.report.summary, 'Report'); assert.equal(sha(await readFile(join(work, complete.payload.handoff.manifest))), complete.payload.handoff.sha256); });
test('shared tool grant uses the original lease, exact revision and unique operation ID', async () => {
    const { sharedTools } = await import('../src/worker.ts');
    const calls: any[] = [];
    let unknown = 0;
    const post = async (path: string, payload?: any) => { calls.push({ path, payload }); return path.endsWith('/discover') ? [{ id: 'lookup', revision: 'r1', title: 'Lookup', description: 'Test', inputSchema: { type: 'object', properties: {}, additionalProperties: false } }] : { state: 'COMPLETED', value: 'ok' }; };
    const [tool] = await sharedTools(post, task, 'w', () => unknown++);
    assert.equal(tool.name, 'shared_lookup_1');
    await tool.execute('id', {});
    await tool.execute('id2', {});
    assert.deepEqual(calls[1].payload.lease, { workerId: 'w', attemptId: 'a1', leaseToken: 'secret' });
    assert.deepEqual(calls[1].payload.tool, { id: 'lookup', revision: 'r1' });
    assert.notEqual(calls[1].payload.operationId, calls[2].payload.operationId);
    assert.equal(unknown, 0);
});
test('unknown shared tool outcomes are surfaced; no automatic retry', async () => {
    const { sharedTools } = await import('../src/worker.ts');
    let invoked = 0, unknown = 0;
    const post = async (path: string) => path.endsWith('/discover') ? [{ id: 'lookup', revision: 'r1', title: 'Lookup', description: 'Test', inputSchema: { type: 'object' } }] : (invoked++, { state: 'UNKNOWN' });
    const [tool] = await sharedTools(post, task, 'w', () => unknown++);
    await assert.rejects(tool.execute('id', {}));
    assert.equal(invoked, 1);
    assert.equal(unknown, 1);
});

test('registration contract and admission reject native, guarded, image and ambiguous work', () => {
    const caps = workerCapabilities('test-store');
    assert.ok(caps.includes('handoff-store:' + sha('test-store')));
    assert.ok(caps.includes('task-materials-v1'));
    assert.throws(() => workerCapabilities(''));
    assert.ok(supportsClaim({...task, requiredCapabilities: ['general-work','skill-files-v1','general-agent-v1']}, caps));
    assert.ok(supportsClaim({...task, subjectType:'goal-discussion', skillRef:'goal-discussion', requiredCapabilities:['goal-discussion','skill-files-v1']},caps));
    for (const patch of [{subjectType:'flexible-plan'}, {workspace:{}}, {modelImages:[{}]}, {requiredCheckIds:['x']}, {requiredCapabilities:['general-work','execution-guard-v1']}, {requiredCapabilities:['general-work','goal-discussion']}])
        assert.equal(supportsClaim({...task,...patch}, caps), false);
});
test('Codex accepts text reports and cannot claim shared HTTP work', () => {
    const caps = workerCapabilities('test-store', 'codex');
    assert.ok(supportsClaim(task, caps));
    assert.ok(!supportsClaim({ ...task, requiredCapabilities: ['general-work', 'shared-http-tools-v1'] }, caps));
    assert.ok(workerCapabilities('test-store', 'openai').includes('shared-http-tools-v1'));
    const profile = { runtime: 'pi-core', provider: 'codex', model: 'codex-model', effort: 'high' };
    const allowedProfiles = [
        { id: 'api', profile: { ...profile, provider: 'openai' } },
        { id: 'max', profile: { ...profile, effort: 'max' } },
        { id: 'codex', profile },
    ];
    const selected = chooseProfile({ aiGuidance: { version: 'v', allowedProfiles } }, { ...c, provider: 'codex', model: '' });
    assert.equal(selected.start.profileId, 'codex');
    assert.equal(selected.model, 'codex-model');
});
test('invalid heartbeat receipt is lease loss, never a failure or completion receipt', async () => {
    const calls: string[] = [];
    const post = async (path: string) => { calls.push(path); return {}; };
    await assert.rejects(executeClaim(post, task, 'w', c, ['general-work'], '.', '.', new AbortController().signal, 100, async () => { throw Error('must not run'); }), /lease lost/);
    assert.deepEqual(calls, ['/tasks/t%2F1/start','/tasks/t%2F1/heartbeat']);
});
test('additional Plane-frozen member Skills are accepted only after hash verification', () => {
    const t = bundle();
    const ref = {...t.skillFiles.references[0],ref:'member-skill'};
    t.skillFiles.references.push(ref);
    t.skillFiles.packages.push({...t.skillFiles.packages[0],...ref});
    assert.match(frozenSkills(t,['engineering-artifact-protocol']).instruction,/member-skill/);
    t.skillFiles.packages[1].files = [{...t.skillFiles.packages[1].files[0],sha256:'0'.repeat(64)}];
    assert.throws(() => frozenSkills(t,['engineering-artifact-protocol']));
});
