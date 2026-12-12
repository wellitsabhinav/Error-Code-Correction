import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import test from 'node:test';
import {
  DEFAULT_SCENARIO, STAGES, assess, budgetStatus, comparablePair, decisionGroups,
  eligibility, operationCrossover, processStepKg, scenarioIssue, stageInventory, usePhase, validateCohort,
} from './model.mjs';

const evidence = JSON.parse(readFileSync(new URL('./evidence.json', import.meta.url), 'utf8'));
const cohort = id => evidence.cohorts.find(group => group.id === id);
const approx = (actual, expected, tolerance) => assert.ok(Math.abs(actual - expected) < tolerance, `${actual} vs ${expected}`);

test('the projected cohorts admit complete matched designs and retain route and hold exclusions', () => {
  for (const group of evidence.cohorts) assert.equal(validateCohort(group), group);
  const integrated = evidence.cohorts.filter(group => group.boundary === 'sram22-ecc-logic');
  assert.equal(integrated.filter(group => group.candidates.every(c => eligibility(c).length === 0)).length, 4);
  const partial = assess(cohort('sram22-11'), DEFAULT_SCENARIO);
  assert.equal(partial[1].candidate.holdNs, -0.0137477);
  assert.equal(partial[1].candidate.energyJ.write, null);
  assert.ok(partial[1].gates.includes('Hold'));
  assert.equal(partial[1].use, null);
  assert.equal(assess(cohort('family-sky130hd-unfilled'), DEFAULT_SCENARIO)[1].use, null);
  assert.equal(assess(cohort('codec-gf180-nominal'), DEFAULT_SCENARIO)[0].use, null);
});

test('the reference codec scenario reconstructs reported use-phase results and a real workload crossover', () => {
  const group = cohort('codec-asap7-nominal');
  const [hamming, hsiao] = assess(group, DEFAULT_SCENARIO);
  approx(hamming.use.carbonG, 1.273, 0.001);
  approx(hsiao.use.carbonG, 1.252, 0.001);
  approx(hamming.use.carbonG - hsiao.use.carbonG, 0.021, 0.0001);
  const ihp = cohort('codec-ihp-sg13g2-nominal');
  approx(operationCrossover(ihp, ...ihp.candidates, DEFAULT_SCENARIO, 'energyJ'), 55.31655, 0.0001);
  assert.equal(operationCrossover(ihp, ...ihp.candidates, DEFAULT_SCENARIO, 'carbonG'), null);
  const writeHeavy = assess(ihp, {...DEFAULT_SCENARIO, write: 90});
  assert.ok(writeHeavy[0].use.activeW < writeHeavy[1].use.activeW);
  assert.ok(writeHeavy[1].use.carbonG < writeHeavy[0].use.carbonG);
});

test('the fixed-layout timing replay never supplies an operating-energy identity', () => {
  const group = cohort('family-gf180-unfilled');
  const bch = group.candidates.find(c => c.id === 'bch78');
  const rows = group.timing.filter(row => row.candidate === bch.id);
  assert.ok(rows.find(row => row.clockNs === 25).setupNs < 0);
  assert.ok(rows.find(row => row.clockNs === 50).setupNs > 0);
  assert.equal(group.requestMHz, 20);
  const base = usePhase(group, bch, DEFAULT_SCENARIO);
  approx(base.activeW, base.energyJ * 20e6, 1e-13);
});

test('a frontier preserves the guarantee stratum and does not treat zero and unknown idle as equal', () => {
  const family = assess(cohort('family-asap7-unfilled'), DEFAULT_SCENARIO);
  assert.equal(comparablePair(family[0], family[1]), false);
  assert.equal(comparablePair(family[0], family[2]), true);
  assert.deepEqual(decisionGroups(family).map(group => group.size), [2, 1]);
  assert.deepEqual(decisionGroups(family)[0].ppa, ['hsiao']);
  const group = cohort('sram22-13');
  const partial = usePhase(group, group.candidates[0], {...DEFAULT_SCENARIO, idle: 'pattern'});
  assert.equal(partial.carbonG, null);
  const activeOnly = usePhase(group, group.candidates[0], {...DEFAULT_SCENARIO, idle: 'pattern', duty: 100});
  assert.equal(activeOnly.carbonG, activeOnly.activeG);
  assert.ok(scenarioIssue({...DEFAULT_SCENARIO, correct: 51}));
});

test('end-to-end lifecycle inventory uses good dies, preserves blanks, and applies a matched boundary', () => {
  const profile = {
    reference: 'Explicit test inventory', grossDies: 100, yieldPct: 80, sharePct: 50,
    stages: Object.fromEntries(STAGES.map(([key, , basis]) => [key, {value: basis === 'wafer' ? 2 : 0.5, target: 20}])),
  };
  const scenario = {...DEFAULT_SCENARIO, useTarget: 2};
  const whole = stageInventory(profile, 3, scenario, 'whole-sram');
  assert.equal(whole.goodDies, 80);
  assert.equal(whole.fabG, 50);
  assert.equal(whole.totalG, 55);
  assert.equal(budgetStatus(whole.rows.find(row => row.key === 'use').actual, 2), 'Above target');
  assert.equal(stageInventory(profile, 3, scenario, 'registered-codec').totalG, null);
  delete profile.stages.package;
  assert.equal(stageInventory(profile, 3, scenario, 'whole-sram').totalG, null);
  assert.equal(stageInventory({...profile, reference: ''}, 3, scenario, 'whole-sram').fabG, null);
  assert.equal(stageInventory({...profile, yieldPct: 0}, 3, scenario, 'whole-sram').fabG, null);
  const step = {electricity: 10, grid: 0.4, gases: 2, materials: 1, other: 0};
  assert.equal(processStepKg(step), 7);
  assert.equal(processStepKg({...step, materials: null}), null);
});
