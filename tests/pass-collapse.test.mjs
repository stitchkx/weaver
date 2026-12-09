import test from 'node:test';
import assert from 'node:assert/strict';
import {isPassMessage, collapseTimelineMessages} from '../web/pass-collapse.mjs';

test('legacy and tagged PASS messages collapse cleanly without mutating stored messages', () => {
  const legacy = [
    {id: 'm1', kind: 'human', text: '大家怎么看？'},
    {id: 'm2', kind: 'ai', author: '小狐', text: '我建议方案 A。', tag: ''},
    // Legacy untagged PASS message (no tag='pass', only text='本轮没有补充。')
    {id: 'm3', kind: 'ai', author: '阿鸮', text: '本轮没有补充。', tag: ''},
    {id: 'm4', kind: 'ai', author: '蓝鲸', text: '本轮没有补充。', tag: 'pass', raw_text: '重复原话'},
  ];
  const snapshot = JSON.stringify(legacy);

  assert.equal(isPassMessage(legacy[1]), false);
  assert.equal(isPassMessage(legacy[2]), true);
  assert.equal(isPassMessage(legacy[3]), true);

  const collapsed = collapseTimelineMessages(legacy, {hasLeadWriter: true});
  assert.equal(JSON.stringify(legacy), snapshot, 'original stored messages must not be mutated');
  assert.equal(collapsed.length, 3);
  assert.equal(collapsed[2].type, 'pass_group');
  assert.equal(collapsed[2].text, '阿鸮、蓝鲸：本轮无补充');
  assert.equal(collapsed[2].rawItems.length, 1);
  assert.equal(collapsed[2].rawItems[0].text, '重复原话');

  // All-PASS round before lead summary collapses to convergence line
  const allPass = [
    {id: 'm10', kind: 'human', text: '还有补充吗？'},
    {id: 'm11', kind: 'ai', author: '阿鸮', text: '本轮没有补充。', tag: 'pass'},
    {id: 'm12', kind: 'ai', author: '蓝鲸', text: '本轮没有补充。', tag: 'pass'},
    {id: 'm13', kind: 'ai', author: '小狐', text: '最终结论', tag: 'lead_summary'},
  ];
  const conv = collapseTimelineMessages(allPass, {hasLeadWriter: true});
  assert.equal(conv.length, 3);
  assert.equal(conv[1].type, 'pass_group');
  assert.equal(conv[1].text, '讨论已收敛，交给主笔总结');
  assert.equal(conv[2].message.tag, 'lead_summary');
});
