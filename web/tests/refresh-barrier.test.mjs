import test from 'node:test';
import assert from 'node:assert/strict';
import {createRefreshBarrier,createDirectoryRouteRefresh,refreshSections} from '../src/refreshSnapshots.mjs';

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

function directoryResult(values={},failed=[],denied=[]){return {values,failed,denied};}
const ticketsRoute=refreshSections('tickets',[],false);
const directories={buildings:[],elevators:[],technicians:[]};

test('quick return to tickets downloads the tickets but not unchanged directories again',()=>{
 let time=100;
 const gate=createDirectoryRouteRefresh(()=>time);
 const scope='viewer:org:dispatcher';
 assert.deepEqual(gate.select(ticketsRoute,scope,0,true),ticketsRoute);
 gate.complete(directoryResult(directories),scope,0);
 time+=2499;
 assert.deepEqual(gate.select(ticketsRoute,scope,0,true),['tickets']);
 assert.deepEqual(gate.select(['tasks','documents','parts','maintenance','tickets'],scope,0,true),['tasks','documents','parts','maintenance','tickets']);
 time++;
 assert.deepEqual(gate.select(ticketsRoute,scope,0,true),ticketsRoute);
});

test('focus, notifications, reconnect and timer bypass route reuse; epoch and scope fence it',()=>{
 const gate=createDirectoryRouteRefresh(()=>0),scope='viewer:org:dispatcher';
 const barrier=createRefreshBarrier();
 const epoch=barrier.beginRead();
 gate.complete(directoryResult(directories),scope,epoch);
 assert.deepEqual(gate.select(ticketsRoute,scope,epoch,false),ticketsRoute);
 assert.deepEqual(gate.select(ticketsRoute,scope,epoch,true),ticketsRoute,'forced poll clears previously successful timestamps before awaiting result');
 gate.complete(directoryResult(directories),scope,epoch);
 const write=barrier.beginWrite();barrier.endWrite(write);
 const next=barrier.beginRead();assert.notEqual(next,epoch);
 assert.deepEqual(gate.select(ticketsRoute,scope,next,true),ticketsRoute,'writes and manual refresh discard old freshness');
 for(const newScope of ['other:org:dispatcher','viewer:secondOrg:dispatcher','viewer:org:mechanic']){
  gate.complete(directoryResult(directories),scope,next);
  assert.deepEqual(gate.select(ticketsRoute,newScope,next,true),ticketsRoute);
 }
});

test('failed and denied directory requests never establish route freshness',()=>{
 const gate=createDirectoryRouteRefresh(()=>0),scope='viewer:org:dispatcher';
 gate.complete(directoryResult(directories),scope,0);
 gate.complete(directoryResult({buildings:[]},['elevators']),scope,0);
 assert.deepEqual(gate.select(ticketsRoute,scope,0,true),['tickets','elevators']);
 gate.complete(directoryResult({buildings:[]},['elevators'],['elevators']),scope,0);
 assert.deepEqual(gate.select(ticketsRoute,scope,0,true),ticketsRoute);
 gate.complete(directoryResult(directories),scope,0);
 gate.clear();
 assert.deepEqual(gate.select(ticketsRoute,scope,0,true),ticketsRoute);
});
