const test = require('node:test');
const assert = require('node:assert/strict');
const { load, plain } = require('./harness.cjs');

test('describe chooses icon, label and font from kind and format', () => {
  const { ViewModel } = load();
  assert.equal(ViewModel.describe({ kind: 'text', format: 'command' }).mono, true);
  assert.equal(ViewModel.describe({ kind: 'text', format: 'link' }).icon, 'link');
  assert.equal(ViewModel.describe({ kind: 'text', format: 'unknown' }).format, 'text');
  assert.equal(ViewModel.describe({ kind: 'secret', format: 'text' }).icon, 'key');
});

test('headline prefers the title and folds several lines into one', () => {
  const { ViewModel } = load();
  assert.equal(ViewModel.headline({ kind: 'text', title: 'Pods', preview: 'kubectl get pods' }), 'Pods');
  assert.equal(ViewModel.headline({ kind: 'text', title: '', preview: '{\n  "a": 1\n}' }), '{ "a": 1 }');
  assert.equal(ViewModel.headline({ kind: 'image', title: '', width: 4, height: 3 }), 'Image 4×3');
  assert.equal(ViewModel.headline({ kind: 'secret', title: '' }), 'Untitled password');
  assert.equal(ViewModel.headline({ kind: 'card', title: '' }), 'Untitled card');
});

test('groupByDay keeps order and starts a group at every new day', () => {
  const { ViewModel } = load();
  const at = (month, day, hour) => new Date(2026, month, day, hour).getTime();
  const entries = [
    { id: 'a', copied: at(11, 1, 15) },
    { id: 'b', copied: at(11, 1, 9) },
    { id: 'c', copied: at(10, 30, 23) },
    { id: 'd', copied: at(10, 30, 8) },
  ];
  const groups = ViewModel.groupByDay(entries, 'copied', at(11, 1, 16));
  assert.deepEqual(
    plain(groups.map((g) => g.entries.map((e) => e.id))),
    [
      ['a', 'b'],
      ['c', 'd'],
    ]
  );
  assert.deepEqual(plain(groups.map((g) => g.label)), ['Today', 'Yesterday']);
  assert.equal(ViewModel.groupable('recent'), true);
  assert.equal(ViewModel.groupable('copies'), false);
});

test('cssColor accepts only color values', () => {
  const { ViewModel } = load();
  assert.equal(ViewModel.cssColor(' #7c5cf0 '), '#7c5cf0');
  assert.equal(ViewModel.cssColor('rgb(1, 2, 3)'), 'rgb(1, 2, 3)');
  assert.equal(ViewModel.cssColor('red; background: url(x)'), '');
});

test('templates escape interpolated values', () => {
  const { U } = load();
  assert.equal(String(U.h`<b>${'<i>&"'}</b>`), '<b>&lt;i&gt;&amp;&quot;</b>');
  assert.equal(U.highlight('Kubectl get', 'kub'), '<mark>Kub</mark>ectl get');
});
