const test = require('node:test');
const assert = require('node:assert/strict');
const { load, plain } = require('./harness.cjs');

test('pinned entries come first, once', () => {
  const { PickerModel } = load();
  const pinned = [{ id: 'p1' }, { id: 'p2' }];
  const recent = [{ id: 'r1' }, { id: 'p2' }, { id: 'r2' }];
  assert.deepEqual(
    plain(PickerModel.pinnedFirst(pinned, recent).map((e) => e.id)),
    ['p1', 'p2', 'r1', 'r2']
  );
  assert.equal(PickerModel.pinnedFirst(pinned, recent, 3).length, 3);
});

test('selection moves and clamps', () => {
  const { PickerModel } = load();
  const entries = [{ id: 'a' }, { id: 'b' }, { id: 'c' }];
  assert.equal(PickerModel.move(entries, 'a', 1), 'b');
  assert.equal(PickerModel.move(entries, 'c', 6), 'c');
  assert.equal(PickerModel.move(entries, 'b', -6), 'a');
  assert.equal(PickerModel.move(entries, 'gone', 1), 'a');
  assert.equal(PickerModel.move([], 'a', 1), null);
});

test('tabs cycle in both directions', () => {
  const { PickerModel } = load();
  assert.equal(PickerModel.nextTab('all', 1), 'pinned');
  assert.equal(PickerModel.nextTab('all', -1), 'secrets');
  assert.equal(PickerModel.nextTab('secrets', 1), 'all');
});

test('keys map to commands', () => {
  const { PickerModel } = load();
  const key = (props) => PickerModel.command({ key: '', code: '', ...props });
  assert.equal(key({ key: 'Enter' }).name, 'copy');
  assert.equal(key({ key: 'Enter', shiftKey: true }).name, 'copy-username');
  assert.deepEqual({ ...key({ code: 'Digit3', altKey: true }) }, { name: 'copy-index', index: 2 });
  assert.deepEqual({ ...key({ code: 'Digit4', ctrlKey: true }) }, { name: 'tab', view: 'secrets' });
  assert.equal(key({ code: 'KeyE', ctrlKey: true }).name, 'reveal');
  assert.equal(key({ key: 'Tab', shiftKey: true }).step, -1);
  assert.equal(key({ key: 'a' }), null); // typing goes to the search field
});
