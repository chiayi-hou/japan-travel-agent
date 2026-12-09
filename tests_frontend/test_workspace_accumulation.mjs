// Execute real block merge helpers in isolation; no network or DOM dependency.
import fs from 'node:fs';
import vm from 'node:vm';
import assert from 'node:assert/strict';
const src=fs.readFileSync(new URL('../static/app.js',import.meta.url),'utf8');
const helper=src.slice(src.indexOf('function mergeWorkspaceBlocks('),src.indexOf('function dismissible('));
const hash=src.match(/^function hash\(str\).*$/m)[0];
const ctx=vm.createContext({});vm.runInContext(hash+'\n'+helper,ctx);
const prices={kind:'table',title:'Prices',rows:[['Dec',104.44]]};
const weather={kind:'table',title:'Weather',rows:[['Dec',10]]};
const revised={...prices,rows:[['Dec',105]]};
const result=ctx.mergeWorkspaceBlocks([prices],[weather,prices,revised]);
assert.equal(result.length,3);assert.equal(result[0],prices);assert.equal(result[1],weather);assert.equal(result[2],revised);
assert.equal(ctx.mergeWorkspaceBlocks(result,[]).length,3);
assert.equal(ctx.workspaceBlockId(prices),ctx.workspaceBlockId(JSON.parse(JSON.stringify(prices))));
assert.match(src,/state\.blocks=mergeWorkspaceBlocks\(state\.blocks,rest\)/);
assert.doesNotMatch(src,/if\(rest\.length\)state\.blocks=rest/);
console.log('PASS cumulative workspace merge, duplicate suppression, stable hide keys, empty response and send integration');
