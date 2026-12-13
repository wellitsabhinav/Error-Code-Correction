import {electricityCarbonG, processStepKg, stageInventory, STAGES} from './model.mjs';

const ports = ['1RW', '1R1W', '2RW'];
const positive = value => Number.isFinite(value) && value > 0;
const count = value => Number.isSafeInteger(value) && value > 0;
const nonnegative = value => Number.isFinite(value) && value >= 0;
const declared = value => typeof value === 'string' && value.trim().length > 0;

export function validateMacro(macro) {
  if (!macro || !['id', 'label', 'stack', 'cell'].every(key => declared(macro[key])) || !ports.includes(macro.ports)
    || !count(macro.depth) || !count(macro.width) || !positive(macro.widthUm) || !positive(macro.heightUm)) {
    throw new Error('A macro needs a named stack and cell, supported port contract and positive LEF dimensions.');
  }
  return macro;
}

export function planSram(spec, data, parity) {
  const {depth, payload, codeword, banks, replicas, placement, mapping, port, stack} = spec;
  if (![depth, payload, codeword, banks, replicas].every(count) || codeword < payload || banks > depth) {
    throw new Error('Enter positive integer sizes, codeword bits at least payload bits, and at most one bank per word.');
  }
  if (!['packed', 'sidecar'].includes(placement) || !['contiguous', 'interleaved'].includes(mapping) || !ports.includes(port)) {
    throw new Error('Select a supported storage organization and port contract.');
  }
  if (replicas > 1 && port !== '1RW') throw new Error('Read replication requires the single-port broadcast-write organization.');
  const sidecar = placement === 'sidecar' && codeword > payload;
  const laneSpecs = [{role: sidecar ? 'Data' : 'Codeword', view: data, bits: sidecar ? payload : codeword}];
  if (sidecar) laneSpecs.push({role: 'Parity', view: parity, bits: codeword - payload});
  const bankDepth = Math.ceil(depth / banks);
  const lanes = laneSpecs.map(({role, view, bits}) => {
    validateMacro(view);
    if (view.stack !== stack || view.ports !== port) throw new Error(`${view.label} has a different stack or port contract.`);
    const across = Math.ceil(bits / view.width);
    const rows = Math.ceil(bankDepth / view.depth);
    const copies = across * rows * banks * replicas;
    return {role, macro: view.id, requiredBits: bits, across, rows, copies,
            physicalBits: copies * view.depth * view.width, footprintUm2: copies * view.widthUm * view.heightUm};
  });
  const sum = key => lanes.reduce((acc, lane) => acc + lane[key], 0);
  const physicalBits = sum('physicalBits');
  const logicalStoredBits = depth * codeword * replicas;
  if (!Number.isSafeInteger(physicalBits) || !Number.isSafeInteger(logicalStoredBits) || !Number.isFinite(sum('footprintUm2'))) {
    throw new Error('This organization exceeds the supported integer capacity range.');
  }
  return {lanes, bankDepth, physicalBits, unusedBits: physicalBits - logicalStoredBits, footprintUm2: sum('footprintUm2'),
          copies: sum('copies'), addressBank: mapping === 'interleaved' ? 'address mod banks' : 'floor(address / words per bank)',
          addressRow: mapping === 'interleaved' ? 'floor(address / banks)' : 'address mod words per bank'};
}

export function characterizeNode(profile, operands, scenario, recipe) {
  const voltage = profile.voltage;
  const {wlFf, wlCharges, blFf, blSwingMv, blCharges, logicFf, logicCharges, activeUa, idleUa, otherPj, rateMHz} = operands;
  const sourced = declared(operands.reference);
  const charge = (cap, swing, events) => sourced && positive(voltage) && [cap, swing, events].every(nonnegative) && swing <= voltage
    ? voltage * cap * 1e-15 * swing * events : null;
  const leakageW = current => sourced && nonnegative(current) && positive(voltage) ? voltage * current * 1e-6 : null;
  const parts = {
    wordlineJ: charge(wlFf, voltage, wlCharges), bitlineJ: charge(blFf, blSwingMv === null ? null : blSwingMv * 1e-3, blCharges),
    logicJ: charge(logicFf, voltage, logicCharges), activeLeakageJ: positive(rateMHz) && leakageW(activeUa) !== null ? leakageW(activeUa) / (rateMHz * 1e6) : null,
    otherJ: sourced && nonnegative(otherPj) ? otherPj * 1e-12 : null,
  };
  const values = Object.values(parts);
  const activeJ = values.every(nonnegative) ? values.reduce((sum, value) => sum + value, 0) : null;
  const idleW = leakageW(idleUa);
  const duty = nonnegative(scenario.duty) && scenario.duty <= 100 ? scenario.duty / 100 : null;
  const averageW = duty !== null && (duty === 0 || activeJ !== null && positive(rateMHz)) && (duty === 1 || idleW !== null)
    ? (duty === 0 ? 0 : duty * activeJ * rateMHz * 1e6) + (duty === 1 ? 0 : (1 - duty) * idleW) : null;
  const grid = nonnegative(scenario.gridStart) && nonnegative(scenario.gridEnd) ? (scenario.gridStart + scenario.gridEnd) / 2 : null;
  const useG = electricityCarbonG(averageW, scenario.years, grid);
  return {profileId: profile.id, voltage, ...parts, activeJ, idleW, useG, fabrication: recipe ? modelRecipe(profile, recipe) : null};
}

function modelRecipe(profile, recipe) {
  if (recipe.profileId !== profile.id || recipe.stack !== profile.stack || !declared(recipe.reference)
    || !Array.isArray(recipe.steps) || !recipe.steps.length) {
    throw new Error('The process recipe must identify this exact stack and node profile with a source reference and exclusive steps.');
  }
  const keys = STAGES.filter(([, , basis]) => basis === 'wafer').map(([key]) => key);
  const steps = recipe.steps.map(step => {
    if (!keys.includes(step.stage) || !declared(step.name)) throw new Error('Every process step needs a known wafer stage and name.');
    return {stage: step.stage, name: step.name, kgPerWafer: processStepKg(step)};
  });
  const stages = Object.fromEntries(keys.map(key => {
    const amounts = steps.filter(step => step.stage === key).map(step => step.kgPerWafer);
    return [key, {value: amounts.length && amounts.every(nonnegative) ? amounts.reduce((sum, value) => sum + value, 0) : null}];
  }));
  const allocation = stageInventory({...recipe, stages}, null, {useTarget: null}, 'registered-codec');
  return {steps, stages, fabG: allocation.fabG, goodDies: allocation.goodDies};
}

function burstWeights(wordBits, ways, offset, span) {
  const block = wordBits * ways;
  const end = offset + span - 1;
  const groups = Math.floor(end / block) - Math.floor(offset / block);
  const weights = new Map();
  const include = (length, repetitions = 1) => {
    const base = Math.floor(length / ways);
    const tail = length % ways;
    for (const [weight, words] of [[base, ways - tail], [base + 1, tail]]) {
      if (weight && words) weights.set(weight, (weights.get(weight) ?? 0) + words * repetitions);
    }
  };
  if (groups === 0) include(span);
  else {
    include(block - offset % block);
    if (groups > 1) include(block, groups - 1);
    include(end % block + 1);
  }
  return [...weights].map(([weight, words]) => ({weight, words})).sort((a, b) => a.weight - b.weight);
}

export function characterizeColumnMux(spec, profile, scenario) {
  const {depth, wordBits, banks, replicas, muxRatio, ways, strikeOffset, strikeSpan, corrects, detectsThrough} = spec;
  if (![depth, wordBits, banks, replicas, muxRatio, ways, strikeSpan].every(count) || banks > depth
    || !Number.isInteger(Math.log2(muxRatio)) || muxRatio % ways !== 0
    || ![strikeOffset, corrects, detectsThrough].every(value => Number.isSafeInteger(value) && value >= 0)
    || detectsThrough < corrects || !['selected', 'all'].includes(spec.precharge)) {
    throw new Error('Use a power-of-two mux ratio, interleave ways that divide it, and a valid strike and ECC contract.');
  }
  const rows = Math.ceil(Math.ceil(depth / banks) / muxRatio);
  const columns = wordBits * muxRatio;
  const cells = rows * columns * banks * replicas;
  if (!Number.isSafeInteger(cells)) throw new Error('This array exceeds the supported integer capacity range.');
  const offsetInRow = strikeOffset < columns && strikeSpan <= columns - strikeOffset;
  const weights = offsetInRow ? burstWeights(wordBits, ways, strikeOffset, strikeSpan) : null;
  const fault = weights && {
    weights, maxBitsPerWord: weights.at(-1)?.weight ?? 0,
    correctableWords: weights.reduce((sum, row) => sum + (row.weight <= corrects ? row.words : 0), 0),
    detectableWords: weights.reduce((sum, row) => sum + (row.weight > corrects && row.weight <= detectsThrough ? row.words : 0), 0),
    outsideGuarantee: weights.reduce((sum, row) => sum + (row.weight > detectsThrough ? row.words : 0), 0),
  };
  const stages = Math.log2(muxRatio);
  const nodes = wordBits * (muxRatio - 1) * banks * replicas;
  const known = value => declared(spec.reference) && nonnegative(value);
  const wlFf = known(spec.wlFfPerColumn) ? spec.wlFfPerColumn * columns : null;
  const blFf = known(spec.blFfPerRow) && known(spec.blFixedFf) ? spec.blFfPerRow * rows + spec.blFixedFf : null;
  const prechargedColumns = spec.precharge === 'all' ? columns : wordBits;
  const delayPs = stages === 0 ? 0 : known(spec.muxOhms) && known(spec.muxLoadFf) ? stages * Math.log(2) * spec.muxOhms * spec.muxLoadFf * 1e-3 : null;
  const areaUm2 = known(spec.cellAreaUm2) && (nodes === 0 || known(spec.muxAreaUm2)) ? cells * spec.cellAreaUm2 + nodes * (spec.muxAreaUm2 ?? 0) : null;
  const voltage = profile.voltage;
  const swing = spec.blSwingMv === null ? null : spec.blSwingMv * 1e-3;
  const chargeJ = wlFf !== null && blFf !== null && nonnegative(swing) && swing <= voltage
    ? 1e-15 * voltage * (voltage * wlFf + swing * blFf * prechargedColumns) : null;
  const useW = chargeJ !== null && positive(spec.rateMHz) && nonnegative(scenario.duty) && scenario.duty <= 100
    ? chargeJ * spec.rateMHz * 1e6 * scenario.duty / 100 : null;
  const grid = nonnegative(scenario.gridStart) && nonnegative(scenario.gridEnd) ? (scenario.gridStart + scenario.gridEnd) / 2 : null;
  return {rows, columns, cells, muxStages: stages, muxNodes: nodes, fault, wlFf, blFf, prechargedColumns, delayPs, areaUm2, chargeJ,
          chargeUseG: electricityCarbonG(useW, scenario.years, grid)};
}
