import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {readFileSync} from 'node:fs';
import test from 'node:test';
import {fileURLToPath} from 'node:url';
import {characterizeColumnMux, characterizeNode, planSram} from './hardware.mjs';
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
  const [decision] = decisionGroups(writeHeavy);
  assert.deepEqual(decision.activeChoices, ['extended_hamming']);
  assert.deepEqual(decision.useChoices, ['hsiao']);
  approx(decision.activeChoiceRegretG, 0.02144, 0.0001);
});

test('latency and initiation limits admit variants by their measured contract', () => {
  const group = structuredClone(cohort('codec-asap7-nominal'));
  group.maxLatencyCycles = 2;
  group.candidates[1].latencyCycles = 2;
  group.candidates[1].initiationIntervalCycles = 1;
  const results = assess(validateCohort(group), DEFAULT_SCENARIO);
  assert.deepEqual(results.map(row => row.latencyCycles), [1, 2]);
  assert.deepEqual(decisionGroups(results)[0].ppa, ['extended_hamming', 'hsiao']);
  group.candidates[1].initiationIntervalCycles = 2;
  assert.ok(assess(group, DEFAULT_SCENARIO)[1].gates.includes('Latency / throughput'));
  group.candidates[1].initiationIntervalCycles = 1;
  group.maxLatencyCycles = 1;
  assert.equal(assess(group, DEFAULT_SCENARIO)[1].use, null);
});

test('the CLI replays a Studio export and recomputes its results', () => {
  const input = {studioExport: 1, cohort: cohort('codec-ihp-sg13g2-nominal'), scenario: {...DEFAULT_SCENARIO, write: 90}, results: []};
  const run = spawnSync(process.execPath, [fileURLToPath(new URL('./evaluate.mjs', import.meta.url)), '-'], {
    input: JSON.stringify(input), encoding: 'utf8',
  });
  assert.equal(run.status, 0, run.stderr);
  const replay = JSON.parse(run.stdout);
  assert.equal(replay.results.length, 2);
  assert.deepEqual(replay.decisions[0].useChoices, ['hsiao']);
  approx(replay.decisions[0].activeChoiceRegretG, 0.02144, 0.0001);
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

test('macro tiling exposes the stored-bit and port effects of a stronger code', () => {
  const [data, parity] = evidence.macros;
  const base = {depth: 256, payload: 64, codeword: 72, banks: 1, replicas: 1, stack: 'SKY130HD',
                placement: 'sidecar', mapping: 'contiguous', port: '1RW'};
  const secded = planSram(base, data, parity);
  assert.equal(secded.copies, 2);
  assert.equal(secded.unusedBits, 0);
  approx(secded.footprintUm2, 260331.5664, 0.0001);
  const bch = planSram({...base, codeword: 78}, data, parity);
  assert.equal(bch.copies, 3);
  assert.equal(bch.unusedBits, 512);
  const polar = planSram({...base, codeword: 128, placement: 'packed', banks: 2, mapping: 'interleaved'}, data);
  assert.equal(polar.copies, 4);
  assert.equal(polar.addressBank, 'address mod banks');
  assert.throws(() => planSram({...base, port: '1R1W'}, data, parity), /port contract/);
});

test('node physics uses the selected VDD and a matching process recipe only', () => {
  const sky = evidence.physicsProfiles.find(profile => profile.id === 'sky130_tt');
  const asap = evidence.physicsProfiles.find(profile => profile.id === 'asap7_tt');
  const operands = {reference: 'Explicit circuit-model inputs', wlFf: 100, wlCharges: 1, blFf: 50, blSwingMv: 200,
                    blCharges: 2, logicFf: 20, logicCharges: 3, activeUa: 1, idleUa: 0.2, otherPj: 0, rateMHz: 100};
  const step = {electricity: 4, grid: 0.5, gases: 0, materials: 0, other: 0};
  const recipe = {profileId: sky.id, stack: sky.stack, reference: 'Explicit process-model inputs', grossDies: 100,
                  yieldPct: 80, sharePct: 50, steps: ['substrate', 'feol', 'beol', 'sort'].map(stage => ({...step, stage, name: stage}))};
  const modeledSky = characterizeNode(sky, operands, DEFAULT_SCENARIO, recipe);
  const modeledAsap = characterizeNode(asap, operands, DEFAULT_SCENARIO);
  approx(modeledSky.wordlineJ * 1e12, 0.324, 1e-12);
  approx(modeledSky.bitlineJ * 1e12, 0.036, 1e-12);
  assert.ok(modeledSky.useG > modeledAsap.useG);
  assert.equal(modeledSky.fabrication.fabG, 50);
  assert.equal(modeledAsap.fabrication, null);
  assert.throws(() => characterizeNode(asap, operands, DEFAULT_SCENARIO, recipe), /exact stack and node profile/);
  assert.equal(characterizeNode(sky, {...operands, activeUa: null}, DEFAULT_SCENARIO).useG, null);
});

test('column mux sizing couples adjacent faults, RC, geometry and charge carbon', () => {
  const sky = evidence.physicsProfiles.find(profile => profile.id === 'sky130_tt');
  const base = {depth: 256, wordBits: 72, banks: 1, replicas: 1, strikeOffset: 0, strikeSpan: 2, corrects: 1,
                detectsThrough: 2, precharge: 'all', reference: 'Explicit test circuit', wlFfPerColumn: 0.5,
                blFfPerRow: 0.25, blFixedFf: 10, blSwingMv: 200, rateMHz: 100, muxOhms: 1000,
                muxLoadFf: 6, cellAreaUm2: 1, muxAreaUm2: 2};
  const direct = characterizeColumnMux({...base, muxRatio: 1, ways: 1}, sky, DEFAULT_SCENARIO);
  const mux = characterizeColumnMux({...base, muxRatio: 4, ways: 2}, sky, DEFAULT_SCENARIO);
  assert.deepEqual([direct.rows, direct.columns, direct.fault.detectableWords], [256, 72, 1]);
  assert.deepEqual([mux.rows, mux.columns, mux.fault.correctableWords], [64, 288, 2]);
  assert.deepEqual([mux.wlFf, mux.blFf, mux.muxNodes], [144, 26, 216]);
  approx(mux.delayPs, 8.317766, 1e-6);
  assert.ok(mux.areaUm2 > direct.areaUm2);
  assert.ok(mux.chargeUseG > direct.chargeUseG);
  const crossing = characterizeColumnMux({...base, strikeOffset: 141, strikeSpan: 8, muxRatio: 4, ways: 2}, sky, DEFAULT_SCENARIO);
  assert.deepEqual(crossing.fault.weights, [{weight: 1, words: 1}, {weight: 2, words: 2}, {weight: 3, words: 1}]);
  assert.equal(characterizeColumnMux({...base, muxRatio: 4, ways: 2, reference: ''}, sky, DEFAULT_SCENARIO).chargeUseG, null);
});
