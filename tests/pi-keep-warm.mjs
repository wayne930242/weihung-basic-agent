import assert from 'node:assert/strict';
import test from 'node:test';
import { EventEmitter } from 'node:events';
import { mkdtempSync, mkdirSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import astraCompaction from '../pi/extensions/astra-compaction.ts';
import { keepWarm } from '../pi/extensions/keep-warm.ts';

const delay = 50 * 60_000;
const model = { provider: 'claude-bridge', id: 'claude-fable-5-2', contextWindow: 1_000_000 };
function setup(t, child = false, register = astraCompaction) {
  t.mock.timers.enable({ apis: ['setTimeout', 'Date'], now: 1000 });
  const home = mkdtempSync(join(tmpdir(), 'warm-'));
  const old = { HOME: process.env.HOME, PI_SUBAGENT_AUTO_EXIT: process.env.PI_SUBAGENT_AUTO_EXIT };
  process.env.HOME = home;
  process.env.PI_SUBAGENT_AUTO_EXIT = child ? '1' : '0';
  t.after(() => {
    for (const [key, value] of Object.entries(old)) if (value === undefined) delete process.env[key]; else process.env[key] = value;
    rmSync(home, { recursive: true, force: true });
  });
  const api = new EventEmitter(), events = new EventEmitter(), journal = [], calls = [];
  register({ events, on: api.on.bind(api), appendEntry: (...args) => journal.push(args) });
  const ctx = { model, sessionManager: { getSessionId: () => 'main' }, isIdle: () => true,
    hasPendingMessages: () => false, getContextUsage: () => ({ tokens: 50_000 }) };
  const emit = (name, fields = {}) => api.emit(name, fields, ctx);
  const tasks = (status, sessionId = 'main') => events.emit('todo:changed', { v: 1, sessionId, tasks: [{ status }] });
  const loops = (...loops) => {
    mkdirSync(join(home, '.pi', 'loops'), { recursive: true });
    writeFileSync(join(home, '.pi', 'loops', 'loops-main.json'), JSON.stringify({ loops }));
  };
  const run = (fields = {}) => {
    emit('agent_start');
    events.emit('claude-bridge:cache-ready', { v: 1, sessionId: 'main', modelId: model.id, tokens: 50_000, at: Date.now(),
      async ping(signal) { calls.push(signal); return { ok: true, at: Date.now(), cacheRead: 49_998, cacheWrite: 19 }; }, ...fields });
    emit('agent_settled');
  };
  const tick = async (ms = delay) => { t.mock.timers.tick(ms); await new Promise(setImmediate); };
  emit('session_start');
  return { ctx, emit, events, tasks, loops, run, tick, journal, calls };
}

test('50 minutes since the cache read, four pings at most, custom telemetry only and a fresh budget next run', async t => {
  const { run, tick, tasks, journal, calls, emit } = setup(t);
  tasks('pending'); tasks('pending', 'other'); run({ at: Date.now() - 500 });
  await tick(delay - 501); assert.equal(calls.length, 0);
  await tick(1); assert.equal(calls.length, 1);
  for (let i = 0; i < 5; i++) { emit('agent_settled'); await tick(); }
  assert.equal(calls.length, 4); assert.equal(journal.length, 4);
  for (const [name, row] of journal) {
    assert.equal(name, 'claude-cache-warm'); assert.equal(row.cacheRead, 49_998); assert.equal(row.cacheWrite, 19);
    assert.ok(row.elapsedMs >= 0); assert.equal(row.v, 1);
  }
  tasks('in_progress'); run(); await tick(); assert.equal(calls.length, 5);
});

test('a wall clock that runs behind the timer waits out the rest instead of dropping every ping', async t => {
  const { run, tick, tasks, calls } = setup(t);
  tasks('pending'); run();
  const real = Date.now;
  Date.now = () => real() - 1;
  t.after(() => { Date.now = real; });
  await tick(); assert.equal(calls.length, 0);
  await tick(1); assert.equal(calls.length, 1);
});

test('a draft in progress blocks a ping even when pi is idle; a later turn can use a shortened interval', async t => {
  let drafting = true;
  const { tasks, run, tick, calls } = setup(t, false, pi => keepWarm(pi, () => drafting, 3000));
  tasks('in_progress'); run(); await tick(3000); assert.equal(calls.length, 0);
  drafting = false; run(); await tick(2999); assert.equal(calls.length, 0);
  await tick(1); assert.equal(calls.length, 1);
});

test('open work is live: other sessions, completed tasks, ended monitors and paused or expired loops do not count', async t => {
  const { tasks, events, loops, run, tick, calls } = setup(t);
  tasks('pending', 'other'); run(); await tick();
  tasks('pending'); run(); tasks('completed'); await tick();
  events.emit('monitor:started', { monitorId: '1' }); run(); await tick(); assert.equal(calls.length, 1);
  events.emit('monitor:finished', { monitorId: '1' }); await tick(); assert.equal(calls.length, 1);
  loops({ status: 'paused', expiresAt: Date.now() + 2 * delay }, { status: 'active', expiresAt: Date.now() });
  run(); await tick(); assert.equal(calls.length, 1);
  loops({ status: 'active', expiresAt: Date.now() + delay + 1 }); run(); await tick(); assert.equal(calls.length, 2);
});

for (const gate of ['child', 'small', '200k', 'provider', 'pending', 'busy', 'sleep', 'foreign', 'model_select', 'session_tree', 'session_before_compact', 'session_shutdown']) {
  test(`skip ${gate} until another real turn`, async t => {
    const { ctx, tasks, run, tick, emit, calls, journal } = setup(t, gate === 'child');
    tasks('pending');
    if (gate === '200k') ctx.model = { ...model, contextWindow: 200_000 };
    if (gate === 'provider') ctx.model = { ...model, provider: 'other' };
    run(gate === 'small' ? { tokens: 49_999 } : gate === 'foreign' ? { sessionId: 'other' } : {});
    if (gate === 'busy') ctx.isIdle = () => false;
    if (gate === 'pending') ctx.hasPendingMessages = () => true;
    if (gate === 'session_before_compact') emit(gate, { reason: 'manual', branchEntries: [], preparation: { messagesToSummarize: [], turnPrefixMessages: [] } });
    else if (gate.includes('_')) emit(gate);
    await tick(gate === 'sleep' ? 60 * 60_000 : delay);
    await tick(); assert.equal(calls.length, 0); assert.equal(journal.length, 0);
  });
}

for (const reason of ['quota', 'miss', 'partial', 'exception', 'account']) {
  test(`${reason}: no second attempt`, async t => {
    const { tasks, run, tick, journal } = setup(t);
    tasks('pending'); let count = 0;
    run({ async ping() {
      count++;
      if (reason === 'exception') throw Error('private error');
      if (reason === 'account') return undefined;
      return { ok: reason !== 'quota', at: Date.now(), cacheRead: reason === 'quota' ? 50_000 : reason === 'miss' ? 0 : 24_999, cacheWrite: 0 };
    } });
    await tick(); await tick(); assert.equal(count, 1);
    assert.equal(journal.length, reason === 'account' ? 0 : 1);
    assert.doesNotMatch(JSON.stringify(journal), /private error/);
  });
}

test('a new prompt interrupts a ping, late results cannot rearm or cancel a newer timer', async t => {
  const { tasks, run, tick, calls, journal, emit } = setup(t);
  tasks('pending'); let release, signal;
  run({ ping(s) { signal = s; return new Promise(resolve => { release = resolve; }); } });
  await tick(); emit('agent_start'); assert.ok(signal?.aborted);
  run(); release({ ok: true, at: Date.now(), cacheRead: 50_000, cacheWrite: 0 });
  await tick(1); await tick(delay - 1); assert.equal(calls.length, 1); assert.equal(journal.length, 2);
});
