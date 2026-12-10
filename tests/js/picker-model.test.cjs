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
  assert.equal(PickerModel.nextTab('all', -1), 'cards');
  assert.equal(PickerModel.nextTab('cards', 1), 'all');
});

test('the Cards tab lists the values that match the search', () => {
  const { PickerModel } = load();
  const card = {
    id: 'c1',
    title: 'Salam Gold Information',
    groups: [
      { title: 'Basalam', fields: [{ name: 'User Id', value: '26335642' }, { name: 'Vendor Id', value: '1569675' }, { name: 'Note', value: '' }] },
      { title: 'Salam Gold', fields: [{ name: 'User Id', value: '6866681' }] },
    ],
  };
  const values = (search) => plain(PickerModel.fieldRows([card], search).map((row) => row.value));
  assert.deepEqual(values(''), ['26335642', '1569675', '6866681']); // a field without a value is not listed
  assert.deepEqual(values('vendor'), ['1569675']);
  assert.deepEqual(values('basalam user'), ['26335642']);
  assert.deepEqual(values('information'), ['26335642', '1569675', '6866681']); // the card's own title
  assert.deepEqual(values('matched in the note'), ['26335642', '1569675', '6866681']);
  const row = PickerModel.fieldRows([card], 'vendor')[0];
  assert.deepEqual(plain({ id: row.id, group: row.group, field: row.field, heading: row.heading }), { id: 'c1:0:1', group: 0, field: 1, heading: 'Basalam' });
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
