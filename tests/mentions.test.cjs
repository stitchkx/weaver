const {test} = require('node:test');
const assert = require('node:assert/strict');
const {draftNames, suggestions} = require('../web/mentions.js');

const names = draftNames(['direct/p1/team/model', '', 'direct/p2/model', 'codex/model-plus']);
test('configured routes use room naming and consecutive duplicate numbers', () => {
  assert.deepEqual(names, ['model 1号', 'model 2号', 'model-plus']);
  assert.deepEqual(draftNames(['', '', '']), []);
});
test('filters at the caret and replaces the rest of a numbered name', () => {
  const text = '请@MODEL 2号，讨论 @later';
  assert.deepEqual(suggestions(text, text.indexOf('DEL'), names), {start:1, end:text.indexOf('，'), matches:names});
  assert.deepEqual(suggestions('@model 2', 8, names).matches, ['model 2号']);
});
test('email, text after a mention, unknown names and empty rosters have no suggestions', () => {
  for (const text of ['me@example', 'me@', '@unknown', '@model-plus done', '@model-plus\n']) {
    assert.equal(suggestions(text, text.length, names), null);
  }
  assert.equal(suggestions('@', 1, []), null);
});
