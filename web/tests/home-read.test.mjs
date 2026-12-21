import test from 'node:test';
import assert from 'node:assert/strict';
import {createHomeRead} from '../src/homeRead.mjs';

const latch=()=>{let finish;const promise=new Promise(resolve=>{finish=resolve;});return {promise,finish};};
const tick=async()=>{await Promise.resolve();await Promise.resolve();};
test('manual refresh followed by focus starts two requests, not four',async()=>{
 const jobs=[createHomeRead(),createHomeRead()];
 const pending=[];const applied=[];
 const start=(index)=>jobs[index].run(index?'organization':'all',async(signal,current)=>{
  const gate=latch();pending.push(gate);await gate.promise;if(current())applied.push(index);
 });
 const button=jobs.map((_,i)=>start(i));await tick();
 const focus=jobs.map((_,i)=>start(i));
 assert.equal(pending.length,2);
 assert.deepEqual(button,focus);
 pending.forEach(x=>x.finish());await Promise.all(focus);
 assert.deepEqual(applied,[0,1]);
});
test('new scope or filter cancels old result and does not wait for it',async()=>{
 const job=createHomeRead();const gate=latch();const applied=[];
 let previousSignal;
 const old=job.run('org-1:open',async(signal,current)=>{previousSignal=signal;await gate.promise;if(current())applied.push('old');});
 await tick();
 await job.run('org-2:all',async(_signal,current)=>{if(current())applied.push('new');});
 assert.equal(previousSignal.aborted,true);
 gate.finish();await old;
 assert.deepEqual(applied,['new']);
});
test('multiple confirmed invalidations require exactly one trailing read and retries remain possible',async()=>{
 const job=createHomeRead();const gate=latch();const applied=[];
 const first=job.run('all',async(_signal,current)=>{await gate.promise;if(current())applied.push('stale');});
 await tick();
 const newRead=async(_signal,current)=>{if(current())applied.push('fresh');};
 job.run('all',newRead,{invalidate:true});job.run('all',newRead,{invalidate:true});
 gate.finish();await first;
 assert.deepEqual(applied,['fresh']);
 await assert.rejects(job.run('all',async()=>{throw Error('offline');}),/offline/);
 await job.run('all',async()=>applied.push('retry'));
 assert.deepEqual(applied,['fresh','retry']);
});
