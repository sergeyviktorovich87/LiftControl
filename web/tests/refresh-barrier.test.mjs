import test from 'node:test';
import assert from 'node:assert/strict';
import {createRefreshBarrier} from '../src/refreshSnapshots.mjs';

test('poll cannot start inside a manual refresh or overwrite its result',()=>{
 const gate=createRefreshBarrier();
 const before=gate.beginRead(),write=gate.beginWrite();
 assert.equal(gate.beginRead(),null);
 assert.equal(gate.canRead(before),false);
 assert.equal(gate.canWrite(write),true);
 gate.endWrite(write);
 assert.equal(gate.canRead(before),false);
 assert.equal(gate.canRead(gate.beginRead()),true);
});

test('overlapping interactive writes keep the newest and block polling until settled',()=>{
 const gate=createRefreshBarrier();
 const root=gate.beginWrite(),target=gate.beginWrite();
 assert.equal(gate.canWrite(root),false);
 assert.equal(gate.canWrite(target),true);
 gate.endWrite(target);
 assert.equal(gate.beginRead(),null);
 gate.endWrite(root);
 const poll=gate.beginRead();gate.invalidate();
 assert.equal(gate.canRead(poll),false);
});
