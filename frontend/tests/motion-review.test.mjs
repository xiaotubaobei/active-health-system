import test from 'node:test';
import assert from 'node:assert/strict';
import { kneeSegments, nearestMeasurement } from '../src/utils/motionReview.js';

test('missing angles and detection gaps are not interpolated into a continuous curve', () => {
  const curve = [{time_sec:0, knee:90}, {time_sec:0.1, knee:null}, {time_sec:0.2, knee:0},
    {time_sec:1.5, knee:180}, {time_sec:1.6, knee:NaN}];
  const lines = kneeSegments(curve, 'knee', 2);
  assert.equal(lines.length, 3);
  assert.equal(lines[0], '40.00,95.00');
  assert.equal(lines[1], '94.00,170.00');
  assert.equal(lines[2], '445.00,20.00');
  assert.deepEqual(kneeSegments(curve, 'knee', 0), []);
});

test('cursor shows no measurement in a missing-data interval', () => {
  const rows = [{time_sec:0.1}, {time_sec:0.2}, {time_sec:2}];
  assert.equal(nearestMeasurement(rows, 0.18), rows[1]);
  assert.equal(nearestMeasurement(rows, 1), null);
  assert.equal(nearestMeasurement([], 0), null);
});
