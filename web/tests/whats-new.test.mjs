import {test} from 'node:test';
import assert from 'node:assert/strict';
import {claimReleaseNotes} from '../src/whatsNew.mjs';
function storage(){
 const entries=new Map();
 return {getItem:key=>entries.get(key),setItem:(key,value)=>entries.set(key,value)};
}
test('opens once per version and honors a persisted claim after reload',()=>{
 const browser={localStorage:storage(),sessionStorage:storage()};
 assert.equal(claimReleaseNotes('1',browser),true);
 assert.equal(claimReleaseNotes('1',browser),false);
 assert.equal(claimReleaseNotes('2',browser),true);
 browser.localStorage.setItem('liftcontrol-whats-new:3','1');
 assert.equal(claimReleaseNotes('3',browser),false);
});
test('blocked local storage falls back to session storage',()=>{
 const browser={get localStorage(){throw new Error('blocked');},sessionStorage:storage()};
 assert.equal(claimReleaseNotes('4',browser),true);
 assert.equal(browser.sessionStorage.getItem('liftcontrol-whats-new:4'),'1');
});
test('blocked browser storage never prevents using the page',()=>{
 assert.equal(claimReleaseNotes('5',{}),true);
 assert.equal(claimReleaseNotes('5',{}),false);
});
