import {characterizeColumnMux, characterizeNode, planSram, validateMacro} from './hardware.mjs';

const fields = {
  wlFf: 'WL capacitance (fF)', wlCharges: 'WL charges / request', blFf: 'BL capacitance (fF)',
  blSwingMv: 'BL recharge swing (mV)', blCharges: 'BL charges / request', logicFf: 'Logic capacitance (fF)',
  logicCharges: 'Logic charges / request', activeUa: 'Active leakage (µA)', idleUa: 'Idle current (µA)',
  otherPj: 'Other energy (pJ/request)', rateMHz: 'Active rate (MHz)',
};
const engines = {timing: 'OpenSTA timing', formal: 'Yosys formal proof', macro: 'SRAM macro binding'};
const muxFields = {
  muxRatio: ['Column mux ratio', 4], ways: ['Physical interleave ways', 2], strikeOffset: ['First upset column', 0],
  strikeSpan: ['Adjacent upset columns', 2], corrects: ['Correct through weight', 1], detectsThrough: ['Detect through weight', 2],
  wlFfPerColumn: ['WL fF per column'], blFfPerRow: ['BL fF per row'], blFixedFf: ['Fixed BL fF'],
  muxOhms: ['Mux stage resistance (Ω)'], muxLoadFf: ['Mux stage load (fF)'], cellAreaUm2: ['Bitcell area (µm²)'], muxAreaUm2: ['2:1 mux area (µm²)'],
};

export function mountWorkbench(data, ui, scenario) {
  const {$, el, options, row, format, numeric, download, repositoryLink} = ui;
  const macros = new Map(data.macros.map(macro => [macro.id, macro]));
  const builtin = new Set(macros.keys());
  const profiles = new Map(data.physicsProfiles.map(profile => [profile.id, profile]));
  const recipes = new Map();
  const saved = new Map();
  const savedMux = new Map();

  function numberField(parent, id, labelText, initial) {
    const label = el('label', labelText);
    const input = el('input');
    input.id = id;
    input.type = 'number';
    input.min = '0';
    input.step = initial === undefined ? 'any' : '1';
    input.value = initial ?? '';
    label.append(input);
    parent.append(label);
  }

  function loadMacroChoices() {
    const candidates = [...macros.values()].filter(macro => macro.stack === $('macro-stack').value && macro.ports === $('macro-ports').value);
    const entries = candidates.map(macro => [macro.id, macro.label]);
    for (const [id, defaultIndex] of [['data-view', 0], ['parity-view', 1]]) {
      const selected = entries.find(([key]) => key === $(id).value) ?? entries[defaultIndex] ?? entries[0];
      options($(id), entries, selected?.[0]);
    }
  }

  function loadStackChoices(stack = 'SKY130HD') {
    const names = [...new Set([...macros.values(), ...profiles.values()].map(item => item.stack))].sort();
    options($('macro-stack'), names.map(name => [name, name]), stack);
    loadMacroChoices();
  }

  function showViews(chosen) {
    const list = el('ul');
    for (const macro of chosen.filter(Boolean)) {
      const item = el('li', `${macro.label} · ${macro.ports} · ${format(macro.widthUm)} × ${format(macro.heightUm)} µm.`);
      for (const [kind, view] of Object.entries(macro.views ?? {})) {
        item.append(el('br'));
        if (builtin.has(macro.id)) item.append(repositoryLink(kind.toUpperCase(), view.source), ' ');
        item.append(el('code', view.sha256));
      }
      list.append(item);
    }
    $('macro-sources').replaceChildren(list);
  }

  function updatePlan() {
    const spec = {stack: $('macro-stack').value, port: $('macro-ports').value, placement: $('macro-placement').value,
                  mapping: $('macro-mapping').value};
    for (const key of ['depth', 'payload', 'codeword', 'banks', 'replicas']) spec[key] = numeric($(`macro-${key}`));
    const sidecar = spec.placement === 'sidecar' && spec.codeword > spec.payload;
    const dataView = macros.get($('data-view').value);
    const parityView = sidecar ? macros.get($('parity-view').value) : null;
    $('parity-label').hidden = !sidecar;
    showViews([...new Set([dataView, parityView])]);
    try {
      if (!dataView || sidecar && !parityView) throw new Error('Load a macro receipt that matches the stack and port contract.');
      const plan = planSram(spec, dataView, parityView);
      const table = el('table');
      const head = table.createTHead().insertRow();
      for (const column of ['Lane', 'Slices across', 'Row tiles / bank', 'Copies', 'Footprint (mm²)']) head.append(el('th', column));
      const body = table.createTBody();
      for (const lane of plan.lanes) row(body, [lane.role, String(lane.across), String(lane.rows), String(lane.copies), format(lane.footprintUm2, 1e-6)]);
      const scroll = el('div', undefined, 'scroll');
      scroll.append(table);
      const details = el('div', undefined, 'decision');
      details.append(el('p', `${plan.copies} macro instances · ${format(plan.footprintUm2, 1e-6)} mm² summed footprint · ${format(plan.unusedBits)} unused physical bits.`),
        el('p', `Bank = ${plan.addressBank}. Row = ${plan.addressRow}.`),
        el('p', 'Clock closure, bank conflicts, physical adjacency, periphery and power require implementation evidence.'));
      if (spec.replicas > 1) details.append(el('p', 'Replicas use coherent broadcast writes. Verify fanout, scheduling and hazards in the wrapper.'));
      $('macro-plan').replaceChildren(scroll, details);
    } catch (error) {
      $('macro-plan').replaceChildren(el('p', error.message, 'error'));
    }
  }

  function profileState() {
    const profileId = $('node-profile').value;
    const operands = Object.fromEntries(Object.keys(fields).map(key => [key, numeric($(`physics-${key}`))]));
    operands.reference = $('physics-reference').value;
    return {profileId, operands, scenario: scenario(), recipe: recipes.get(profileId), mux: muxState(operands)};
  }

  function muxState(operands) {
    return {
      depth: numeric($('macro-depth')), wordBits: numeric($('macro-codeword')), banks: numeric($('macro-banks')),
      replicas: numeric($('macro-replicas')), precharge: $('mux-precharge').value, reference: $('mux-reference').value,
      blSwingMv: operands.blSwingMv, rateMHz: operands.rateMHz,
      ...Object.fromEntries(Object.keys(muxFields).map(key => [key, numeric($(`mux-${key}`))])),
    };
  }

  function updateMux() {
    const {profileId, scenario: deployed, mux} = profileState();
    const profile = profiles.get(profileId);
    const output = $('mux-results');
    savedMux.set(profileId, mux);
    try {
      const direct = characterizeColumnMux({...mux, muxRatio: 1, ways: 1}, profile, deployed);
      const proposal = characterizeColumnMux(mux, profile, deployed);
      const table = el('table');
      const head = table.createTHead().insertRow();
      for (const title of ['Modeled quantity', 'Direct 1:1', 'Selected mux']) head.append(el('th', title));
      const body = table.createTBody();
      const pair = (label, value) => row(body, [label, value(direct), value(proposal)]);
      pair('Rows × columns per bank', x => `${format(x.rows)} × ${format(x.columns)}`);
      pair('Storage cells + 2:1 muxes', x => `${format(x.cells)} + ${format(x.muxNodes)}`);
      pair('Max upset bits in one word', x => format(x.fault?.maxBitsPerWord));
      pair('Correct / detect / outside guarantee', x => x.fault ? `${x.fault.correctableWords} / ${x.fault.detectableWords} / ${x.fault.outsideGuarantee}` : 'Outside modeled row');
      pair('Selected WL / BL fF', x => `${format(x.wlFf)} / ${format(x.blFf)}`);
      pair('Cell + mux area (µm²)', x => format(x.areaUm2));
      pair('Mux stage delay (ps)', x => format(x.delayPs));
      pair('WL + BL energy (pJ/access)', x => format(x.chargeJ, 1e12));
      pair('WL + BL use CO₂e (g)', x => format(x.chargeUseG));
      const scroll = el('div', undefined, 'scroll');
      scroll.append(table);
      output.replaceChildren(scroll, el('p', 'This row topology models contiguous injected masks and one active wordline. Mux delay and WL/BL energy cover the declared components. Layout, field incidence, timing closure and array leakage have separate evidence.', 'small quiet decision'));
    } catch (error) {
      output.replaceChildren(el('p', error.message, 'error'));
    }
  }

  function updatePhysics() {
    const {profileId, operands, scenario: deployed, recipe} = profileState();
    const profile = profiles.get(profileId);
    saved.set(profileId, operands);
    const panel = $('physics-results');
    const result = characterizeNode(profile, operands, deployed, recipe);
    panel.replaceChildren(
      el('p', `Wordline ${format(result.wordlineJ, 1e12)} pJ · bitline ${format(result.bitlineJ, 1e12)} pJ · logic ${format(result.logicJ, 1e12)} pJ · active leakage ${format(result.activeLeakageJ, 1e12)} pJ per request.`),
      el('p', `Modeled active energy ${format(result.activeJ, 1e12)} pJ/request · idle ${format(result.idleW, 1000)} mW.`),
      el('p', `Modeled use ${format(result.useG)} g CO₂e · allocated fabrication ${format(result.fabrication?.fabG)} g CO₂e.`),
    );
    $('recipe-status').textContent = recipe ? `${result.fabrication.steps.length} steps loaded for ${profile.stack}.` : 'Load a compatible process recipe to calculate fabrication.';
    if (recipe) {
      const list = el('ul');
      for (const step of result.fabrication.steps) list.append(el('li', `${step.name} · ${format(step.kgPerWafer)} kg CO₂e / wafer`));
      panel.append(list);
    }
    updateMux();
  }

  function loadProfile() {
    const profile = profiles.get($('node-profile').value);
    const previous = saved.get(profile.id);
    $('physics-reference').value = previous?.reference ?? '';
    for (const key of Object.keys(fields)) $(`physics-${key}`).value = previous?.[key] ?? '';
    const oldMux = savedMux.get(profile.id);
    $('mux-reference').value = oldMux?.reference ?? '';
    $('mux-precharge').value = oldMux?.precharge ?? 'all';
    for (const [key, [, initial]] of Object.entries(muxFields)) $(`mux-${key}`).value = oldMux ? oldMux[key] ?? '' : initial ?? '';
    $('device-context').textContent = `${profile.model} · ${profile.corner} · ${profile.voltage} V · ${profile.temperature} °C. `
      + (profile.holdPowerW === null ? 'Schematic hold power unavailable in this profile.'
        : `Reference 6T hold power ${format(profile.holdPowerW, 1e12)} pW per cell. Supply matched array current for deployment.`);
    $('device-source').replaceChildren(repositoryLink('Compact-model evidence', profile.source));
    updatePhysics();
  }

  function showReceipt(receipt) {
    if (receipt.workbench !== 1 || !Object.hasOwn(engines, receipt.kind) || typeof receipt.status !== 'string') {
      throw new Error('Select a local workbench receipt.');
    }
    if (receipt.kind === 'macro' && receipt.status === 'VIEWS_BOUND') {
      const macro = validateMacro(receipt.macro);
      if (macros.has(macro.id)) throw new Error('This macro ID is already loaded. Use a new ID for a new view identity.');
      macros.set(macro.id, macro);
      $('macro-ports').value = macro.ports;
      loadStackChoices(macro.stack);
      $('data-view').value = macro.id;
      updatePlan();
    }
    const panel = $('engine-receipt');
    panel.replaceChildren(el('h3', `${engines[receipt.kind]} · ${receipt.status}`), el('p', receipt.scope ?? receipt.error ?? ''));
    if (receipt.metrics) {
      const m = receipt.metrics;
      panel.append(el('p', `Setup WNS ${format(m.setupWnsNs)} ns (${format(m.setupViolations)} violations) · hold WNS ${format(m.holdWnsNs)} ns (${format(m.holdViolations)} violations).`));
    }
    if (receipt.counterexampleSha256) {
      const witness = el('p', 'Counterexample SHA-256 ');
      witness.append(el('code', receipt.counterexampleSha256));
      panel.append(witness);
    }
    const list = el('ul');
    for (const files of Object.values(receipt.inputs ?? {})) {
      if (!Array.isArray(files)) continue;
      for (const file of files) {
        const item = el('li', `${file.sourceName} · `);
        item.append(el('code', file.sha256));
        list.append(item);
      }
    }
    panel.append(list);
  }

  function onJsonFile(button, input, consume, onError) {
    $(button).addEventListener('click', () => $(input).click());
    $(input).addEventListener('change', async ({target}) => {
      const file = target.files[0];
      target.value = '';
      if (!file) return;
      try {
        if (file.size > 2_000_000) throw new Error('Select a JSON file under 2 MB.');
        consume(JSON.parse(await file.text()));
      } catch (error) { onError(error.message); }
    });
  }

  loadStackChoices();
  updatePlan();
  $('planner').addEventListener('input', ({target}) => {
    if (['macro-stack', 'macro-ports'].includes(target.id)) loadMacroChoices();
    updatePlan();
    updateMux();
  });
  for (const [key, label] of Object.entries(fields)) numberField($('physics-inputs'), `physics-${key}`, label);
  for (const [key, [label, initial]] of Object.entries(muxFields)) numberField($('mux-inputs'), `mux-${key}`, label, initial);
  options($('node-profile'), [...profiles.values()].map(p => [p.id, `${p.stack} · ${p.corner} · ${p.voltage} V · ${p.temperature} °C`]),
    [...profiles.values()].find(profile => profile.stack === $('macro-stack').value)?.id);
  $('node-profile').addEventListener('change', loadProfile);
  $('physics-inputs').addEventListener('input', updatePhysics);
  $('mux-inputs').addEventListener('input', updateMux);
  loadProfile();
  onJsonFile('load-receipt', 'receipt-file', showReceipt, message => $('engine-receipt').replaceChildren(el('p', message, 'error')));
  onJsonFile('load-recipe', 'recipe-file', recipe => {
    const {profileId, operands, scenario: deployed} = profileState();
    characterizeNode(profiles.get(profileId), operands, deployed, recipe);
    recipes.set(profileId, recipe);
    updatePhysics();
  }, message => { $('recipe-status').textContent = message; });
  $('recipe-template').addEventListener('click', () => {
    const {profileId} = profileState();
    download({profileId, stack: profiles.get(profileId).stack, reference: '', grossDies: null, yieldPct: null, sharePct: null,
              steps: ['substrate', 'feol', 'beol', 'sort'].map(stage => ({stage, name: stage, electricity: null, grid: null, gases: null, materials: null, other: null}))},
             'greens-process-recipe.json');
  });
  $('export-node').addEventListener('click', () => download(profileState(), 'greens-node-characterization.json'));
  return updatePhysics;
}
