const test = require('node:test');
const assert = require('node:assert/strict');
const { load, plain } = require('./harness.cjs');

/** A Native whose answers the test releases by hand, in any order. */
function controlledNative() {
  const calls = [];
  return {
    calls,
    call(method, params) {
      return new Promise((resolve) => calls.push({ method, params, resolve }));
    },
  };
}

const settle = () => new Promise((resolve) => setTimeout(resolve, 0));
const answer = (call, ids) => call.resolve({ ok: true, entries: ids.map((id) => ({ id })), total: ids.length });

test('switching away and back before an answer does not show the other view', async () => {
  const native = controlledNative();
  const { Store } = load(['store.js'], { Native: native });
  Store.setStatus({ settings: { sort: 'recent' }, counts: {}, revision: 1 });
  Store.ui({ view: 'links' });
  Store.ui({ view: 'all' });
  const views = native.calls.map((call) => call.params.view);
  assert.deepEqual(plain(views), ['all', 'links', 'all']);
  answer(native.calls[1], ['link-1']); // the Links answer arrives late
  answer(native.calls[2], ['all-1', 'all-2']);
  answer(native.calls[0], ['stale']);
  await settle();
  assert.deepEqual(plain(Store.state.list.entries.map((entry) => entry.id)), ['all-1', 'all-2']);
});

test('the same query is not asked twice while it is on its way', () => {
  const native = controlledNative();
  const { Store } = load(['store.js'], { Native: native });
  const status = { settings: { sort: 'recent' }, counts: {}, revision: 4 };
  Store.setStatus(status);
  Store.setStatus(status);
  Store.ui({ selected: null });
  assert.equal(native.calls.length, 1);
  Store.setStatus({ ...status, revision: 5 }); // entries changed: ask again
  assert.equal(native.calls.length, 2);
});
