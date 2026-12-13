import {
  DEFAULT_SCENARIO, STAGES, assess, budgetStatus, comparablePair, decisionGroups,
  operationCrossover, processStepKg, scenarioIssue, usePhase, validateCohort,
} from './model.mjs';
import {CATALOG, SCANNERS, SERVICES, SOURCES} from './references.mjs';

const $ = id => document.getElementById(id);
const REPO = 'https://github.com/wellitsabhinav/Error-Code-Correction/blob/main/';
const PALETTE = ['#177849', '#a55a12', '#425eb2', '#94658f', '#537369', '#784339'];
const BOUNDARY = {
  'registered-codec': 'Registered codec and clocked harness',
  'sram22-ecc-logic': 'SRAM22 ECC-logic scope',
  'whole-sram': 'Whole SRAM · imported evidence',
};
const PRESETS = {balanced: [50, 0, 0], read: [10, 0, 0], write: [90, 0, 0], stress: [10, 20, 10]};
const SCENARIO_FIELDS = ['years', 'duty', 'gridStart', 'gridEnd', 'write', 'correct', 'double', 'cap'];
const ALLOCATION_FIELDS = ['reference', 'grossDies', 'yieldPct', 'sharePct'];
const state = {cohorts: [], current: null, candidate: null, scenario: {...DEFAULT_SCENARIO}, inventories: new Map()};
const numberFormat = new Intl.NumberFormat('en', {maximumSignificantDigits: 5});
const compactFormat = new Intl.NumberFormat('en', {notation: 'compact', maximumSignificantDigits: 4});

function format(value, scale = 1) {
  if (!Number.isFinite(value)) return '—';
  const scaled = value * scale;
  return scaled && Math.abs(scaled) < 0.0001 ? scaled.toExponential(3) : numberFormat.format(scaled);
}

function el(tag, content, className) {
  const node = document.createElement(tag);
  if (content !== undefined) node.textContent = content;
  if (className) node.className = className;
  return node;
}

function link(label, url) {
  const anchor = el('a', label);
  anchor.href = url;
  anchor.target = '_blank';
  anchor.rel = 'noopener noreferrer';
  return anchor;
}

function repositoryLink(label, path) {
  const encodedPath = path.split('/').map(encodeURIComponent).join('/');
  return link(label, REPO + encodedPath);
}

function options(select, entries, selected) {
  select.replaceChildren(...entries.map(([value, title]) => new Option(title, value)));
  if (selected !== undefined) select.value = selected;
}

function row(body, cells) {
  const tr = body.insertRow();
  for (const value of cells) tr.insertCell().append(value);
  return tr;
}

function numeric(input) {
  return Number.isFinite(input.valueAsNumber) ? input.valueAsNumber : null;
}

function notify(message, error = false) {
  $('notice').textContent = message;
  $('notice').hidden = !message;
  $('notice').dataset.error = String(error);
}

function updateInputs() {
  for (const key of SCENARIO_FIELDS) $(key).value = state.scenario[key] ?? '';
  $('idle').value = state.scenario.idle;
  $('preset').value = Object.keys(PRESETS).find(name => PRESETS[name].every(
    (share, i) => share === state.scenario[['write', 'correct', 'double'][i]],
  )) ?? 'custom';
}

function activeInventory() {
  const current = state.inventories.get(state.current.id) ?? {};
  state.inventories.set(state.current.id, current);
  return current[state.candidate] ??= {stages: {}};
}

function activeResults() {
  return assess(state.current, state.scenario, state.inventories.get(state.current.id));
}

function showView(id) {
  for (const view of document.querySelectorAll('.view')) view.hidden = view.id !== id;
  for (const button of document.querySelectorAll('[data-view]')) {
    if (button.dataset.view === id) button.setAttribute('aria-current', 'page');
    else button.removeAttribute('aria-current');
  }
  if (id === 'compare' && state.current) renderChart();
}

function populateSelectors() {
  const platforms = [...new Set(state.cohorts.map(group => group.platform))];
  options($('stack'), platforms.map(platform => [platform, platform]), state.current.platform);
  options($('cohort'), state.cohorts.filter(group => group.platform === state.current.platform)
    .map(group => [group.id, group.label]), state.current.id);
  const qualified = state.cohorts.filter(group => group.candidates.some(candidate => candidate.qualifiedSource)).length;
  $('population-count').textContent = `${platforms.length} stacks · ${qualified} cohorts with admitted data`;
}

function selectCohort(cohort) {
  state.current = cohort;
  state.candidate = cohort.candidates[0].id;
  populateSelectors();
  $('condition').textContent = `${cohort.condition} · ${format(cohort.clockNs)} ns`;
  $('boundary').textContent = BOUNDARY[cohort.boundary];
  const codec = cohort.boundary === 'registered-codec';
  $('write-label').textContent = codec ? 'Encode (%)' : 'Write (%)';
  $('read-label').textContent = codec ? 'Clean decode (%)' : 'Clean read (%)';
  const latency = cohort.latencyCycles === null ? 'Latency unavailable'
    : `${cohort.latencyCycles} ${cohort.latencyCycles === 1 ? 'cycle' : 'cycles'} shared latency`;
  $('matrix-note').textContent = `${format(cohort.requestMHz)} M requests/s when active · ${latency} · Area reports standard cells.`;
  $('idle').options[1].disabled = cohort.candidates.every(candidate => candidate.idleW.pattern === null);
  if ($('idle').options[1].disabled) state.scenario.idle = 'zero';
  updateInputs();
  options($('inventory-candidate'), cohort.candidates.map(candidate => [candidate.id, candidate.label]), state.candidate);
  mountInventory();
  renderProvenance();
  render();
}

function renderProvenance() {
  const cohort = state.current;
  const section = $('provenance');
  const context = el('p', `${cohort.imported ? 'User-supplied evidence' : cohort.campaign}. ${BOUNDARY[cohort.boundary]}. `);
  if (cohort.source && !cohort.imported) context.append(repositoryLink('Campaign methods', cohort.source));
  if (cohort.macro) context.append(` Macro organization: ${cohort.macro}.`);
  const list = el('ul');
  for (const candidate of cohort.candidates) {
    const item = el('li');
    const label = `${candidate.label} record`;
    const reference = cohort.imported ? el('span', `${label} · ${candidate.source}`) : repositoryLink(label, candidate.source);
    item.append(reference, ' · ', el('code', candidate.sha256));
    list.append(item);
  }
  section.replaceChildren(context, list);
  if (cohort.timing?.length && !cohort.imported) {
    const scroll = el('div', undefined, 'scroll');
    scroll.tabIndex = 0;
    scroll.setAttribute('aria-label', 'Scrollable fixed-layout timing table');
    const table = el('table');
    const header = table.createTHead().insertRow();
    for (const name of ['Design', 'Liberty', 'Clock, ns', 'Setup WNS, ns', 'Hold WNS, ns', 'Decision']) {
      header.append(el('th', name));
    }
    const body = table.createTBody();
    for (const t of cohort.timing) {
      const valid = Number.isFinite(t.setupNs) && t.setupNs >= 0 && Number.isFinite(t.holdNs)
        && t.holdNs >= 0 && t.holdViolations === 0;
      row(body, [cohort.candidates.find(candidate => candidate.id === t.candidate).label,
        t.corner === 'nominal' ? 'Nominal' : `${t.corner} · fixed RC`, format(t.clockNs),
        format(t.setupNs), format(t.holdNs), valid ? 'Closes' : 'Fails / incomplete']);
    }
    scroll.append(table);
    section.append(el('p', 'Fixed-layout extracted STA checks each target. Workload energy uses the cohort clock above.'), scroll);
  }
}

function renderComparison(results) {
  const body = $('design-rows');
  body.replaceChildren();
  for (const {candidate, use, inventory, gates} of results) {
    const name = el('div');
    name.append(el('strong', candidate.label), el('small', SERVICES[candidate.service] ?? candidate.service));
    const admitted = gates.length === 0;
    const flag = el('div');
    flag.append(el('span', admitted ? (state.current.imported ? 'Source-declared' : 'Admitted') : 'Excluded',
      admitted ? 'pill' : 'pill unavailable'));
    if (!admitted) flag.append(el('small', candidate.status || gates.join(' · ')));
    const overhead = (candidate.storedBits / state.current.payloadBits - 1) * 100;
    const carbon = el('div', format(use?.carbonG));
    if (state.scenario.useTarget !== null) carbon.append(el('small', budgetStatus(use?.carbonG ?? null, state.scenario.useTarget)));
    row(body, [name, `${candidate.storedBits} (+${format(overhead)}%)`, format(candidate.areaUm2),
      `${format(candidate.setupNs)} / ${format(candidate.holdNs)}`, `${format(use?.activeW, 1000)} / ${format(use?.idleW, 1000)}`,
      carbon, format(inventory.totalG), flag]);
  }
  const groups = decisionGroups(results).filter(group => group.size > 1);
  const labels = new Map(results.map(({candidate}) => [candidate.id, candidate.label]));
  const renderFront = front => front ? front.map(id => labels.get(id)).join(', ') : 'unavailable';
  const frontier = $('frontiers');
  frontier.replaceChildren();
  if (groups.length === 0) frontier.textContent = 'A ranked comparison requires two qualified designs with the same guaranteed service.';
  for (const group of groups) {
    const label = SERVICES[group.service] ?? group.service;
    const comparison = ` · PPA ${renderFront(group.ppa)} · with use-phase CO₂e ${renderFront(group.withUse)}`;
    frontier.append(el('strong', label), comparison, el('span', ` · whole lifecycle ${renderFront(group.lifecycle)}`), el('br'));
  }
  const sameService = groups.length === 1 ? results.filter(result => result.candidate.service === groups[0].service
    && !result.gates.length && Number.isFinite(result.use?.carbonG)) : [];
  const ordered = sameService.toSorted((a, b) => a.use.carbonG - b.use.carbonG);
  const lead = ordered[0];
  const tied = lead && ordered[1] && lead.use.carbonG === ordered[1].use.carbonG;
  $('leader').textContent = lead && ordered.length > 1 ? (tied ? 'Tied' : lead.candidate.label) : '—';
  $('leader-note').textContent = lead && ordered.length > 1 ? `${format(lead.use.carbonG)} g CO₂e · ${BOUNDARY[state.current.boundary]}` : '';
  const reference = sameService[0];
  const alternative = sameService[1];
  $('break-even').textContent = sameService.length === 2 && comparablePair(reference, alternative)
    ? `Tie condition: ${alternative.candidate.label} minus ${reference.candidate.label} allows ${format(reference.use.carbonG - alternative.use.carbonG)} g CO₂e of difference in all remaining terms.`
    : 'A pairwise carbon tie requires two comparable use-phase records.';
  const firstUse = results.find(result => result.use)?.use;
  $('requests').textContent = firstUse ? compactFormat.format(firstUse.requests) : '—';
  const totals = results.filter(result => result.inventory.totalG !== null);
  $('lifecycle').textContent = totals.length ? `${totals.length} modeled` : 'Unavailable';
  $('lifecycle-note').textContent = state.current.boundary === 'whole-sram' ? 'Enter the matched lifecycle inventory in Carbon budget.' : 'Macro use and calibrated fabrication are outside the bundled energy scope.';
}

function renderChart() {
  const cohort = state.current;
  const canvas = $('chart');
  const {width, height} = canvas.getBoundingClientRect();
  if (!cohort || !width || !height) return;
  const axis = $('axis').value;
  const factor = axis === 'energyJ' ? 1e12 : 1;
  const title = cohort.boundary === 'registered-codec' ? 'Encode share' : 'Write share';
  const unit = axis === 'energyJ' ? 'pJ / request' : 'g CO₂e / unit';
  const end = Math.max(0, 100 - state.scenario.correct - state.scenario.double);
  const series = scenarioIssue(state.scenario) ? [] : cohort.candidates.map((candidate, i) => ({
    candidate, color: PALETTE[i % PALETTE.length],
    start: usePhase(cohort, candidate, {...state.scenario, write: 0})?.[axis],
    end: usePhase(cohort, candidate, {...state.scenario, write: end})?.[axis],
  })).filter(line => Number.isFinite(line.start) && Number.isFinite(line.end));
  $('chart-caption').textContent = `${title} varies while fault shares, clock and duty stay fixed. ${unit}.`;
  $('legend').replaceChildren(...series.map(({candidate, color}) => {
    const item = el('span');
    const key = el('i', undefined, 'key');
    key.style.backgroundColor = color;
    item.append(key, candidate.label);
    return item;
  }));
  const pairs = series.flatMap((line, i) => series.slice(i + 1).map(other => [line.candidate, other.candidate]));
  const tie = pairs.map(([left, right]) => ({left, right, share: operationCrossover(cohort, left, right, state.scenario, axis)}))
    .find(pair => pair.share !== null);
  $('crossover').textContent = tie ? `${tie.left.label} and ${tie.right.label} tie at ${format(tie.share)}% ${title.toLowerCase()}.`
    : series.length ? 'The qualified same-service series show no internal crossover in this slice.' : 'Choose a qualified cohort and a valid workload to plot results.';
  canvas.setAttribute('aria-label', series.length ? `${unit} by ${title.toLowerCase()}. Exact scenario values appear in the comparison table.` : 'No qualified series');
  const ratio = window.devicePixelRatio || 1;
  canvas.width = Math.round(width * ratio);
  canvas.height = Math.round(height * ratio);
  const ctx = canvas.getContext('2d');
  ctx.scale(ratio, ratio);
  ctx.font = '13px Segoe UI, system-ui, sans-serif';
  ctx.fillStyle = '#456156';
  if (!series.length) {
    ctx.textAlign = 'center';
    ctx.fillText('No qualified series in this view', width / 2, height / 2);
    return;
  }
  const values = series.flatMap(line => [line.start * factor, line.end * factor]);
  const min = Math.min(...values);
  const max = Math.max(...values);
  const pad = Math.max((max - min) * .12, max * .015, 1e-12);
  const lo = Math.max(0, min - pad);
  const hi = max + pad;
  const margin = {top: 18, right: 24, bottom: 46, left: 76};
  const x = share => margin.left + share / (end || 1) * (width - margin.left - margin.right);
  const y = value => margin.top + (1 - (value - lo) / (hi - lo)) * (height - margin.top - margin.bottom);
  ctx.lineWidth = 1;
  ctx.textBaseline = 'middle';
  for (let i = 0; i <= 4; i++) {
    const value = lo + (hi - lo) * i / 4;
    ctx.strokeStyle = '#dbe8e1';
    ctx.beginPath(); ctx.moveTo(margin.left, y(value)); ctx.lineTo(width - margin.right, y(value)); ctx.stroke();
    ctx.textAlign = 'right';
    ctx.fillText(format(value), margin.left - 8, y(value));
  }
  ctx.textAlign = 'center';
  for (let i = 0; i <= (end ? 4 : 0); i++) ctx.fillText(`${format(end * i / 4)}%`, x(end * i / 4), height - 29);
  ctx.fillText(title, (margin.left + width - margin.right) / 2, height - 12);
  const chosen = Math.max(0, Math.min(state.scenario.write, end));
  ctx.strokeStyle = '#677f72';
  ctx.setLineDash([4, 4]);
  ctx.beginPath(); ctx.moveTo(x(chosen), margin.top); ctx.lineTo(x(chosen), height - margin.bottom); ctx.stroke();
  ctx.setLineDash([]);
  for (const line of series) {
    ctx.strokeStyle = ctx.fillStyle = line.color;
    ctx.lineWidth = 2.4;
    ctx.beginPath(); ctx.moveTo(x(0), y(line.start * factor)); ctx.lineTo(x(end), y(line.end * factor)); ctx.stroke();
    const value = line.start + (line.end - line.start) * chosen / (end || 1);
    ctx.beginPath(); ctx.arc(x(chosen), y(value * factor), 4.3, 0, 2 * Math.PI); ctx.fill();
  }
}

function inputBox(value, label, key, role) {
  const input = document.createElement('input');
  input.type = 'number';
  input.min = '0';
  input.step = 'any';
  input.value = value ?? '';
  input.setAttribute('aria-label', label);
  input.dataset.stage = key;
  input.dataset.role = role;
  return input;
}

function mountInventory() {
  const profile = activeInventory();
  for (const key of ALLOCATION_FIELDS) $(key).value = profile[key] ?? '';
  const body = $('stage-rows');
  body.replaceChildren();
  const result = activeResults().find(result => result.candidate.id === state.candidate);
  for (const stage of result.inventory.rows) {
    const unit = stage.basis === 'wafer' ? 'kg / processed wafer' : 'g / unit';
    const value = stage.basis === 'use' ? 'Workload model' : el('label');
    if (stage.basis !== 'use') value.append(inputBox(stage.value, `${stage.label} inventory, ${unit}`, stage.key, 'value'), el('small', unit));
    const tr = row(body, [stage.label, value, '', inputBox(stage.target, `${stage.label} target, grams`, stage.key, 'target'), '']);
    tr.dataset.stage = stage.key;
  }
}

function renderInventory(results) {
  const result = results.find(row => row.candidate.id === state.candidate);
  const {inventory, use} = result;
  for (const stage of inventory.rows) {
    const tr = [...$('stage-rows').rows].find(row => row.dataset.stage === stage.key);
    tr.cells[2].textContent = format(stage.actual);
    tr.cells[4].textContent = budgetStatus(stage.actual, stage.target);
  }
  const cap = state.scenario.cap;
  const room = use?.remainingG;
  const capText = Number.isFinite(room)
    ? `${room < 0 ? 'Use alone exceeds the cap by' : 'Cap less modeled use leaves'} ${format(Math.abs(room))} g CO₂e${room < 0 ? '.' : ' for all remaining terms.'}`
    : 'Enter a cap and a qualified use scenario to calculate the remaining allowance.';
  $('inventory-summary').replaceChildren(
    el('p', `Allocated fab subtotal ${format(inventory.fabG)} g · expected good dies per wafer ${format(inventory.goodDies)}.`),
    el('p', inventory.totalG === null ? 'Whole-SRAM lifecycle unavailable.' : `Modeled lifecycle ${format(inventory.totalG)} g CO₂e · ${budgetStatus(inventory.totalG, cap)}.`),
    el('p', capText),
  );
}

function render() {
  const issue = scenarioIssue(state.scenario);
  $('scenario-error').hidden = !issue;
  $('scenario-error').textContent = issue ?? '';
  $('read').value = issue ? '—' : format(Math.max(0, 100 - state.scenario.write - state.scenario.correct - state.scenario.double));
  const results = activeResults();
  renderComparison(results);
  renderInventory(results);
  if (!$('compare').hidden) renderChart();
}

function staticSections(data) {
  for (const [title, tier, bits, service, detail, source] of CATALOG) {
    row($('catalog-rows'), [source ? repositoryLink(title, source) : el('strong', title), el('span', tier, `pill${tier === 'Routed' ? '' : ' neutral'}`), format(bits), service, detail]);
  }
  const excluded = $('bch-exclusions');
  excluded.append(el('p', 'The SRAM22 BCH(78,64) identity did not close setup at 10 ns. Timing belongs to the historical v3.2 cohort.'));
  const cases = el('ul');
  for (const item of data.bchSram22) {
    const line = el('li', `Seed ${item.seed} · ${format(item.setupNs)} ns setup WNS · `);
    line.append(repositoryLink('Routed record', item.source));
    cases.append(line);
  }
  excluded.append(cases);
  for (const [title, tier, detail, source] of SOURCES) {
    const card = el('article');
    card.append(el('small', tier), el('h3', title), el('p', detail), link('Source', source));
    $('source-cards').append(card);
  }
  options($('scanner-model'), SCANNERS.map(({label}, index) => [index, label]));
  const scanner = () => {
    const model = SCANNERS[Number($('scanner-model').value)];
    const passes = numeric($('passes'));
    const grid = numeric($('fab-grid'));
    $('scanner-output').value = `${model.kwh} kWh / pass · ${passes !== null && passes >= 0 && grid !== null && grid >= 0
      ? `${format(model.kwh * passes * grid)} kg CO₂e / wafer` : 'Enter the fab grid and passes'}`;
  };
  $('scanner').addEventListener('input', scanner);
  scanner();
  $('step-inputs').addEventListener('input', () => {
    const terms = Object.fromEntries(['electricity', 'grid', 'gases', 'materials', 'other'].map(key => [key, numeric($(`step-${key}`))]));
    const result = processStepKg(terms);
    $('step-result').value = result === null ? 'Unavailable' : format(result);
  });
}

function download(value, filename) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(value, null, 2) + '\n'], {type: 'application/json'}));
  const anchor = el('a');
  anchor.href = url;
  anchor.download = filename;
  anchor.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function evidenceTemplate() {
  return {
    id: 'project-qualified-sram', label: 'Design cohort', platform: 'Your matched stack', campaign: 'Your experiment identity',
    condition: 'Declare PDK, PVT, RC, tool, seed, workload and SDC', boundary: 'whole-sram',
    macro: 'Declare matched macro organization, interface and allocation boundary',
    clockNs: 10, requestMHz: 100, payloadBits: 64, depthWords: 256, latencyCycles: null,
    candidates: [{
      id: 'design-a', label: 'Design A', service: 'w1-correct-w2-detect', storedBits: 72,
      source: 'Path or URL to the matching evidence package', sha256: '0'.repeat(64),
      identity: {rtl: 'RTL SHA-256', macro: 'View SHA-256', layout: 'Routed layout SHA-256', activity: 'Workload and waveform SHA-256'},
      routePassed: false, routeMarkers: null, setupNs: null, holdNs: null, holdViolations: null,
      activityQualified: false, qualifiedSource: false, areaUm2: null, status: 'Evidence pending',
      energyJ: {write: null, read: null, correct: null, double: null}, idleW: {zero: null, pattern: null},
    }],
  };
}

function attachEvents() {
  for (const button of document.querySelectorAll('[data-view], [data-go]')) {
    button.addEventListener('click', () => {
      showView(button.dataset.view ?? button.dataset.go);
      if (button.dataset.go) document.querySelector(`[data-view="${button.dataset.go}"]`).focus();
    });
  }
  $('stack').addEventListener('change', () => selectCohort(state.cohorts.find(group => group.platform === $('stack').value)));
  $('cohort').addEventListener('change', () => selectCohort(state.cohorts.find(group => group.id === $('cohort').value)));
  $('inventory-candidate').addEventListener('change', () => {
    state.candidate = $('inventory-candidate').value;
    mountInventory();
    renderInventory(activeResults());
  });
  $('scenario').addEventListener('input', ({target}) => {
    state.scenario[target.id] = target.id === 'idle' ? target.value : numeric(target);
    if (['write', 'correct', 'double'].includes(target.id)) $('preset').value = 'custom';
    render();
  });
  $('preset').addEventListener('change', ({target}) => {
    if (!PRESETS[target.value]) return;
    [state.scenario.write, state.scenario.correct, state.scenario.double] = PRESETS[target.value];
    updateInputs(); render();
  });
  $('reset').addEventListener('click', () => {
    for (const key of ['years', 'duty', 'gridStart', 'gridEnd', 'write', 'correct', 'double', 'idle']) {
      state.scenario[key] = DEFAULT_SCENARIO[key];
    }
    updateInputs(); render();
  });
  $('axis').addEventListener('change', renderChart);
  new ResizeObserver(renderChart).observe($('chart').parentElement);
  $('allocation').addEventListener('input', ({target}) => {
    if (target.id === 'cap') state.scenario.cap = numeric(target);
    else activeInventory()[target.id] = target.id === 'reference' ? target.value : numeric(target);
    render();
  });
  $('stage-rows').addEventListener('input', ({target}) => {
    const stage = target.dataset.stage;
    if (!stage) return;
    const value = numeric(target);
    if (value !== null && value < 0) { target.value = ''; target.setCustomValidity('Enter a nonnegative value.'); }
    else target.setCustomValidity('');
    const clean = value !== null && value >= 0 ? value : null;
    if (stage === 'use') state.scenario.useTarget = clean;
    else {
      const profile = activeInventory();
      const values = profile.stages[stage] ??= {};
      values[target.dataset.role] = clean;
    }
    render();
  });
  $('template').addEventListener('click', () => download(evidenceTemplate(), 'greens-evidence-template.json'));
  $('export-button').addEventListener('click', () => download({
    studioExport: 1, cohort: state.current, scenario: state.scenario,
    inventories: state.inventories.get(state.current.id) ?? {}, results: activeResults(),
  }, 'greens-ppas-scenario.json'));
  $('import-button').addEventListener('click', () => $('import-file').click());
  $('import-file').addEventListener('change', ({target}) => importFile(target));
}

async function importFile(input) {
  const file = input.files[0];
  input.value = '';
  if (!file) return;
  try {
    if (file.size > 2_000_000) throw new Error('Select a JSON file under 2 MB.');
    const record = JSON.parse(await file.text());
    const exported = record?.studioExport === 1;
    const cohort = validateCohort(exported ? record.cohort : record);
    const candidateIds = new Set(cohort.candidates.map(candidate => candidate.id));
    if (candidateIds.has('__proto__') || candidateIds.has('constructor') || candidateIds.has('prototype')) {
      throw new Error('Use ordinary identifiers for candidate records.');
    }
    const existing = state.cohorts.find(group => group.id === cohort.id);
    const bundled = existing && !existing.imported && JSON.stringify(existing) === JSON.stringify(cohort);
    const selected = bundled ? existing : {...cohort, imported: true, id: existing ? crypto.randomUUID() : cohort.id};
    if (exported) {
      const scenario = {...DEFAULT_SCENARIO, ...record.scenario};
      const issue = scenarioIssue(scenario);
      if (issue || !['zero', 'pattern'].includes(scenario.idle)) throw new Error(issue ?? 'Select a supported idle anchor.');
      const nonnegative = value => value == null || Number.isFinite(value) && value >= 0;
      const inventories = Object.fromEntries(Object.entries(record.inventories ?? {}).filter(([key]) => candidateIds.has(key))
        .map(([key, profile]) => [key, {
          reference: typeof profile.reference === 'string' ? profile.reference : '',
          grossDies: nonnegative(profile.grossDies) ? profile.grossDies : null,
          yieldPct: nonnegative(profile.yieldPct) ? profile.yieldPct : null,
          sharePct: nonnegative(profile.sharePct) ? profile.sharePct : null,
          stages: Object.fromEntries(STAGES.map(([name]) => {
            const {value, target} = profile.stages?.[name] ?? {};
            return [name, {value: nonnegative(value) ? value ?? null : null, target: nonnegative(target) ? target ?? null : null}];
          })),
        }]));
      state.scenario = scenario;
      state.inventories.set(selected.id, inventories);
    }
    if (!bundled) state.cohorts.push(selected);
    selectCohort(selected);
    showView('compare');
    notify(`Loaded ${selected.label}. Imported measurements retain their supplied evidence status.`);
  } catch (error) {
    notify(`Import failed. ${error.message}`, true);
  }
}

try {
  const response = await fetch('./evidence.json');
  if (!response.ok) throw new Error(`Evidence file returned ${response.status}.`);
  const data = await response.json();
  if (data.version !== 1 || !data.cohorts.length) throw new Error('Unsupported evidence version.');
  state.cohorts = data.cohorts;
  staticSections(data);
  attachEvents();
  selectCohort(state.cohorts[0]);
} catch (error) {
  notify(`The evidence could not be loaded. Serve this directory over HTTP. ${error.message}`, true);
  for (const button of document.querySelectorAll('button')) button.disabled = true;
}
