export const OPERATIONS = ['write', 'read', 'correct', 'double'];
export const STAGES = [
  ['substrate', 'Wafer and upstream materials', 'wafer'],
  ['feol', 'Front end and middle of line', 'wafer'],
  ['beol', 'Back end of line', 'wafer'],
  ['sort', 'Wafer sort and allocated fab services', 'wafer'],
  ['package', 'Package and final test', 'unit'],
  ['logistics', 'Distribution', 'unit'],
  ['replacement', 'Expected replacements', 'unit'],
  ['endOfLife', 'End of life', 'unit'],
];
export const USE_FACTOR = 0.34966710055508;
export const DEFAULT_SCENARIO = Object.freeze({
  years: 5, duty: 25, gridStart: USE_FACTOR, gridEnd: USE_FACTOR,
  write: 50, correct: 0, double: 0, idle: 'zero', cap: 10, useTarget: null,
});

const SECONDS_PER_YEAR = 365.25 * 86_400;
const JOULES_PER_KWH = 3_600_000;
const number = (value, min = 0, max = Infinity) => Number.isFinite(value) && value >= min && value <= max;
const filled = value => typeof value === 'string' && Boolean(value.trim());

export function scenarioIssue(s) {
  if (!number(s.years, 0.01, 100) || !number(s.duty, 0, 100)) return 'Set lifetime and duty within the indicated ranges.';
  if (!number(s.gridStart) || !number(s.gridEnd)) return 'Enter both nonnegative use-grid factors.';
  if (![s.write, s.correct, s.double].every(x => number(x, 0, 100)) || s.write + s.correct + s.double > 100 + 1e-9) {
    return 'The three entered operation shares must total at most 100%.';
  }
  if (![s.cap, s.useTarget].every(value => value === null || number(value))) return 'Carbon targets must be nonnegative.';
  return null;
}

export function eligibility(c) {
  return [
    [c.routePassed === true && c.routeMarkers === 0, 'Route'],
    [number(c.setupNs), 'Setup'],
    [number(c.holdNs) && c.holdViolations === 0, 'Hold'],
    [c.qualifiedSource === true && c.activityQualified === true && OPERATIONS.every(key => number(c.energyJ[key]))
      && number(c.idleW.zero), 'Activity / provenance'],
  ].filter(([pass]) => !pass).map(([, name]) => name);
}

export function usePhase(cohort, candidate, scenario) {
  if (scenarioIssue(scenario) || eligibility(candidate).length) return null;
  const duty = scenario.duty / 100;
  const shares = {
    write: scenario.write / 100, correct: scenario.correct / 100, double: scenario.double / 100,
    read: Math.max(0, 1 - (scenario.write + scenario.correct + scenario.double) / 100),
  };
  const idleW = candidate.idleW[scenario.idle];
  const rate = cohort.requestMHz * 1e6;
  const seconds = scenario.years * SECONDS_PER_YEAR;
  const grid = (scenario.gridStart + scenario.gridEnd) / 2;
  const energyJ = OPERATIONS.reduce((sum, key) => sum + shares[key] * candidate.energyJ[key], 0);
  const activeW = rate * energyJ;
  const activeG = seconds * duty * activeW / JOULES_PER_KWH * grid * 1000;
  const idleG = duty === 1 ? 0 : number(idleW) ? seconds * (1 - duty) * idleW / JOULES_PER_KWH * grid * 1000 : null;
  const carbonG = idleG === null ? null : activeG + idleG;
  return {
    energyJ, activeW, idleW: idleW ?? null, grid, activeG, idleG, carbonG, requests: seconds * duty * rate,
    remainingG: scenario.cap === null || carbonG === null ? null : scenario.cap - carbonG,
  };
}

export function stageInventory(profile, carbonG, scenario, boundary) {
  const stages = profile.stages ?? {};
  const documented = filled(profile.reference);
  const gross = profile.grossDies;
  const good = Number.isSafeInteger(gross) && gross > 0 && number(profile.yieldPct, 0.000001, 100)
    ? gross * profile.yieldPct / 100 : null;
  const share = number(profile.sharePct, 0.000001, 100) ? profile.sharePct / 100 : null;
  const rows = STAGES.map(([key, label, basis]) => {
    const {value = null, target = null} = stages[key] ?? {};
    const kgToG = good === null || share === null ? null : 1000 * share / good;
    const actual = !documented || !number(value) ? null : basis === 'unit' ? value : kgToG === null ? null : value * kgToG;
    return {key, label, basis, value, target, actual};
  });
  const fab = rows.filter(row => row.basis === 'wafer');
  const availableFab = fab.every(row => row.actual !== null);
  const allNonUse = rows.every(row => row.actual !== null);
  const whole = boundary === 'whole-sram';
  rows.splice(STAGES.findIndex(([key]) => key === 'replacement'), 0, {
    key: 'use', label: whole ? 'SRAM use electricity' : 'Use electricity · measured scope', basis: 'use',
    value: null, target: scenario.useTarget, actual: carbonG,
  });
  const nonUseG = allNonUse ? rows.filter(row => row.key !== 'use').reduce((sum, row) => sum + row.actual, 0) : null;
  const totalG = whole && nonUseG !== null && carbonG !== null ? nonUseG + carbonG : null;
  return {rows, goodDies: good, fabG: availableFab ? fab.reduce((sum, row) => sum + row.actual, 0) : null, nonUseG, totalG};
}

export function budgetStatus(actual, target) {
  if (target === null) return '—';
  if (actual === null) return 'Unavailable';
  return actual <= target ? 'Within target' : 'Above target';
}

export function processStepKg({electricity, grid, gases, materials, other}) {
  if (![electricity, grid, gases, materials, other].every(value => number(value))) return null;
  const co2e = electricity * grid + gases + materials + other;
  return Number.isFinite(co2e) ? co2e : null;
}

export function assess(cohort, scenario, inventories = {}) {
  return cohort.candidates.map(candidate => {
    const use = usePhase(cohort, candidate, scenario);
    const inventory = stageInventory(inventories[candidate.id] ?? {}, use?.carbonG ?? null, scenario, cohort.boundary);
    return {candidate, gates: eligibility(candidate), use, inventory};
  });
}

export function decisionGroups(results) {
  const groups = new Map();
  for (const row of results.filter(row => !row.gates.length && row.use)) {
    const service = row.candidate.service;
    if (!groups.has(service)) groups.set(service, []);
    groups.get(service).push(row);
  }
  return [...groups].map(([service, rows]) => {
    const ppa = row => [row.candidate.areaUm2, row.use.activeW];
    const dominates = (a, b) => a.every((value, i) => value <= b[i]) && a.some((value, i) => value < b[i]);
    const frontier = objectives => rows.every(row => objectives(row).every(value => number(value)))
      ? rows.filter(a => !rows.some(b => dominates(objectives(b), objectives(a)))).map(row => row.candidate.id) : null;
    return {
      service, size: rows.length, ppa: frontier(ppa), withUse: frontier(row => [...ppa(row), row.use.carbonG]),
      lifecycle: frontier(row => [...ppa(row), row.inventory.totalG]),
    };
  });
}

export function operationCrossover(cohort, left, right, scenario, axis) {
  if (left.id === right.id || left.service !== right.service) return null;
  const end = Math.max(0, 100 - scenario.correct - scenario.double);
  const diff = write => {
    const a = usePhase(cohort, left, {...scenario, write})?.[axis];
    const b = usePhase(cohort, right, {...scenario, write})?.[axis];
    return number(a) && number(b) ? b - a : null;
  };
  const d0 = diff(0);
  const d1 = diff(end);
  if (end === 0 || d0 === null || d1 === null || d0 === d1) return null;
  const tie = end * d0 / (d0 - d1);
  return tie >= 0 && tie <= end ? tie : null;
}

export function comparablePair(left, right) {
  return left?.candidate.id !== right?.candidate.id && left?.candidate.service === right?.candidate.service
    && number(left?.use?.carbonG) && number(right?.use?.carbonG);
}

export function validateCohort(cohort) {
  if (!cohort || !['id', 'label', 'platform', 'campaign', 'condition'].every(key => filled(cohort[key]))) {
    throw new Error('Provide an ID, label, platform, campaign, and matched condition.');
  }
  if (!['registered-codec', 'sram22-ecc-logic', 'whole-sram'].includes(cohort.boundary)
    || !Number.isSafeInteger(cohort.payloadBits) || cohort.payloadBits < 1
    || !number(cohort.clockNs, 0.001, 1e9) || !number(cohort.requestMHz, 1e-9, 1000 / cohort.clockNs)
    || !(cohort.latencyCycles === null || Number.isSafeInteger(cohort.latencyCycles) && cohort.latencyCycles >= 0)) {
    throw new Error('Provide a supported boundary, payload size, clock, measured request rate, and shared latency or null.');
  }
  if (cohort.boundary === 'whole-sram' && (!Number.isSafeInteger(cohort.depthWords) || cohort.depthWords < 1 || !filled(cohort.macro))) {
    throw new Error('Whole SRAM records require depth in useful words and a matched macro organization.');
  }
  if (!Array.isArray(cohort.candidates) || cohort.candidates.length < 1 || cohort.candidates.length > 30) {
    throw new Error('Provide between 1 and 30 candidate records.');
  }
  const ids = new Set();
  for (const c of cohort.candidates) {
    if (!c || !['id', 'label', 'service', 'source'].every(key => filled(c[key])) || ids.has(c.id)
      || !/^[a-f0-9]{64}$/i.test(c.sha256) || !c.identity || !Object.keys(c.identity).length
      || !Number.isSafeInteger(c.storedBits) || c.storedBits < cohort.payloadBits
      || ![c.routePassed, c.activityQualified, c.qualifiedSource].every(value => typeof value === 'boolean')
      || ![c.setupNs, c.holdNs].every(value => value === null || Number.isFinite(value))
      || ![c.routeMarkers, c.holdViolations].every(value => value === null || Number.isSafeInteger(value) && value >= 0)
      || ![c.areaUm2, ...OPERATIONS.map(key => c.energyJ?.[key]), c.idleW?.zero, c.idleW?.pattern]
        .every(value => value === null || number(value))) {
      throw new Error(`Invalid candidate ${c?.id ?? 'record'}. Supply explicit nulls for missing measurements and a SHA-256 for the evidence source.`);
    }
    ids.add(c.id);
  }
  return cohort;
}
