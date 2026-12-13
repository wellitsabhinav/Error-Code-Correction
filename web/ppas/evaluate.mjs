import {readFileSync} from 'node:fs';
import {assess, decisionGroups, readScenario} from './model.mjs';

const usage = 'Usage: node web/ppas/evaluate.mjs <scenario.json|->';
const [input, ...extra] = process.argv.slice(2);
if (input === '--help') {
  console.log(usage);
} else if (!input || extra.length) {
  console.error(usage);
  process.exitCode = 2;
} else {
  try {
    const {cohort, scenario, inventories} = readScenario(JSON.parse(readFileSync(input === '-' ? 0 : input, 'utf8')));
    const results = assess(cohort, scenario, inventories);
    console.log(JSON.stringify({studioExport: 1, cohort, scenario, inventories, results, decisions: decisionGroups(results)}, null, 2));
  } catch (error) {
    console.error(error.message);
    process.exitCode = 2;
  }
}
