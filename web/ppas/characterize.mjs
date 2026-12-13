import {readFileSync} from 'node:fs';
import {characterizeColumnMux, characterizeNode} from './hardware.mjs';

const usage = 'Usage: node web/ppas/characterize.mjs <characterization.json|->';
const [input, ...extra] = process.argv.slice(2);
if (input === '--help') {
  console.log(usage);
} else if (!input || extra.length) {
  console.error(usage);
  process.exitCode = 2;
} else {
  try {
    const settings = JSON.parse(readFileSync(input === '-' ? 0 : input, 'utf8'));
    const evidence = JSON.parse(readFileSync(new URL('./evidence.json', import.meta.url), 'utf8'));
    const profile = evidence.physicsProfiles.find(item => item.id === settings.profileId);
    if (!profile) throw new Error('Select a known node profile.');
    const result = characterizeNode(profile, settings.operands ?? {}, settings.scenario ?? {}, settings.recipe);
    let columnMux = null;
    if (settings.mux) {
      try {
        columnMux = {
          reference: characterizeColumnMux({...settings.mux, muxRatio: 1, ways: 1}, profile, settings.scenario ?? {}),
          proposed: characterizeColumnMux(settings.mux, profile, settings.scenario ?? {}),
        };
      } catch (error) {
        columnMux = {error: error.message};
      }
    }
    console.log(JSON.stringify({...settings, profile, result, columnMux}, null, 2));
  } catch (error) {
    console.error(error.message);
    process.exitCode = 2;
  }
}
