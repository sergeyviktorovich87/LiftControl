import {test} from 'node:test';
import assert from 'node:assert/strict';
import {claimReleaseSummary,releaseHistory} from '../src/whatsNew.mjs';
function storage(){
 const m=new Map();
 return {get length(){return m.size;},key:i=>[...m.keys()][i],getItem:k=>m.get(k),setItem:(k,v)=>m.set(k,v)};
}
const notes=Object.fromEntries(['1.0.2','1.0.9','1.0.10','1.0.11'].map(v=>[v,[v]]));
test('legacy mark: combines missed versions numerically, does not include future',()=>{
 const localStorage=storage(),browser={localStorage,sessionStorage:storage()};
 localStorage.setItem('liftcontrol-whats-new:1.0.2','1');
 assert.deepEqual(claimReleaseSummary('1.0.10',browser,notes).map(([v])=>v),['1.0.10','1.0.9']);
 assert.deepEqual(claimReleaseSummary('1.0.10',browser,notes),[]);
 assert.deepEqual(claimReleaseSummary('1.0.9',browser,notes),[]);
});
test('unknown initial version does not claim skipped releases; history remains available',()=>{
 const browser={localStorage:storage()};
 assert.deepEqual(claimReleaseSummary('1.0.11',browser,notes).map(([v])=>v),['1.0.11']);
 assert.equal(releaseHistory(notes,'1.0.11').length,4);
});
test('blocked local storage falls back to session storage',()=>{
 const browser={get localStorage(){throw new Error('blocked');},sessionStorage:storage()};
 assert.equal(claimReleaseSummary('2.0.4',browser,{'2.0.4':['fix']}).length,1);
 assert.equal(browser.sessionStorage.getItem('liftcontrol-whats-new.latest'),'2.0.4');
});
test('blocked storage never prevents using the page',()=>{
 assert.equal(claimReleaseSummary('3.0.0',{}, {'3.0.0':['new']}).length,1);
 assert.deepEqual(claimReleaseSummary('3.0.0',{}, {'3.0.0':['new']}),[]);
});
