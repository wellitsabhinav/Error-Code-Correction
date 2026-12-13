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

export function electricityCarbonG(powerW, years, grid) {
  if (!number(powerW) || !number(years) || !number(grid)) return null;
  const value = powerW * years * SECONDS_PER_YEAR / JOULES_PER_KWH * grid * 1000;
  return Number.isFinite(value) ? value : null;
}

export function scenarioIssue(s) {
  if (!number(s.years, 0.01, 100) || !number(s.duty, 0, 100)) return 'Set lifetime and duty within the indicated ranges.';
  if (!number(s.gridStart) || !number(s.gridEnd)) return 'Enter both nonnegative use-grid factors.';
  if (![s.write, s.correct, s.double].every(x => number(x, 0, 100)) || s.write + s.correct + s.double > 100 + 1e-9) {
    return 'The three entered operation shares must total at most 100%.';
  }
  if (![s.cap, s.useTarget].every(value => value === null || number(value))) return 'Carbon targets must be nonnegative.';
  return null;
}

export function responseCycles(cohort, candidate) {
  return candidate.latencyCycles === undefined ? cohort?.latencyCycles ?? null : candidate.latencyCycles;
}

export function eligibility(c, cohort) {
  const latency = responseCycles(cohort, c);
  const withinLatency = cohort?.maxLatencyCycles == null || number(latency, 0, cohort.maxLatencyCycles);
  const withinRate = c.initiationIntervalCycles == null || cohort == null
    || cohort.requestMHz <= 1000 / (cohort.clockNs * c.initiationIntervalCycles);
  return [
    [c.routePassed === true && c.routeMarkers === 0, 'Route'],
    [number(c.setupNs), 'Setup'],
    [number(c.holdNs) && c.holdViolations === 0, 'Hold'],
    [withinLatency && withinRate, 'Latency / throughput'],
    [c.qualifiedSource === true && c.activityQualified === true && OPERATIONS.every(key => number(c.energyJ[key]))
      && number(c.idleW.zero), 'Activity / provenance'],
  ].filter(([pass]) => !pass).map(([, name]) => name);
}

export function usePhase(cohort, candidate, scenario) {
  if (scenarioIssue(scenario) || eligibility(candidate, cohort).length) return null;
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
  const activeG = electricityCarbonG(duty * activeW, scenario.years, grid);
  const idleG = duty === 1 ? 0 : electricityCarbonG((1 - duty) * (idleW ?? NaN), scenario.years, grid);
  const carbonG = idleG === null || activeG === null ? null : activeG + idleG;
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
    return {candidate, gates: eligibility(candidate, cohort), latencyCycles: responseCycles(cohort, candidate), use, inventory};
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
    const useLatency = rows.some(row => row.latencyCycles !== null);
    const ppa = row => {
      const objectives = [row.candidate.areaUm2, row.use.activeW];
      if (useLatency) objectives.push(row.latencyCycles);
      return objectives;
    };
    const dominates = (a, b) => a.every((value, i) => value <= b[i]) && a.some((value, i) => value < b[i]);
    const frontier = objectives => rows.every(row => objectives(row).every(value => number(value)))
      ? rows.filter(a => !rows.some(b => dominates(objectives(b), objectives(a)))).map(row => row.candidate.id) : null;
    const lowest = metric => {
      const values = rows.map(row => row.use[metric]);
      if (!values.every(value => number(value))) return [];
      const min = Math.min(...values);
      return rows.filter(row => row.use[metric] === min);
    };
    const active = lowest('activeW');
    const use = lowest('carbonG');
    return {
      service, size: rows.length, ppa: frontier(ppa), withUse: frontier(row => [...ppa(row), row.use.carbonG]),
      lifecycle: frontier(row => [...ppa(row), row.inventory.totalG]),
      activeChoices: active.map(row => row.candidate.id), useChoices: use.map(row => row.candidate.id),
      activeChoiceRegretG: active.length === 1 && use.length && number(active[0].use.carbonG)
        ? active[0].use.carbonG - use[0].use.carbonG : null,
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
    || !(cohort.latencyCycles === null || Number.isSafeInteger(cohort.latencyCycles) && cohort.latencyCycles >= 0)
    || !(cohort.maxLatencyCycles == null || Number.isSafeInteger(cohort.maxLatencyCycles) && cohort.maxLatencyCycles >= 0)) {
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
      || ['__proto__', 'constructor', 'prototype'].includes(c.id)
      || !/^[a-f0-9]{64}$/i.test(c.sha256) || !c.identity || typeof c.identity !== 'object' || !Object.keys(c.identity).length
      || !Number.isSafeInteger(c.storedBits) || c.storedBits < cohort.payloadBits
      || !(c.latencyCycles == null || Number.isSafeInteger(c.latencyCycles) && c.latencyCycles >= 0)
      || !(c.initiationIntervalCycles == null || Number.isSafeInteger(c.initiationIntervalCycles) && c.initiationIntervalCycles > 0)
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

export function readScenario(record) {
  if (record?.studioExport !== 1) throw new Error('Expected a GREENS scenario export with studioExport set to 1.');
  const cohort = validateCohort(record.cohort);
  const scenario = Object.fromEntries(Object.entries(DEFAULT_SCENARIO).map(([key, fallback]) => [
    key, Object.hasOwn(record.scenario ?? {}, key) ? record.scenario[key] : fallback,
  ]));
  const issue = scenarioIssue(scenario);
  if (issue || !['zero', 'pattern'].includes(scenario.idle)) throw new Error(issue ?? 'Select a supported idle anchor.');
  const candidateIds = new Set(cohort.candidates.map(candidate => candidate.id));
  const optionalNumber = value => number(value) ? value : null;
  const inventories = Object.fromEntries(Object.entries(record.inventories ?? {}).filter(([key]) => candidateIds.has(key))
    .map(([key, profile]) => [key, {
      reference: typeof profile?.reference === 'string' ? profile.reference : '',
      grossDies: optionalNumber(profile?.grossDies), yieldPct: optionalNumber(profile?.yieldPct),
      sharePct: optionalNumber(profile?.sharePct),
      stages: Object.fromEntries(STAGES.map(([name]) => {
        const {value, target} = profile?.stages?.[name] ?? {};
        return [name, {value: optionalNumber(value), target: optionalNumber(target)}];
      })),
    }]));
  return {cohort, scenario, inventories};
}
