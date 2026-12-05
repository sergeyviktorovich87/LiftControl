import test from 'node:test';
import assert from 'node:assert/strict';
import {mechanicOwns,nextTicketStep,openTicket,commissioningFocus} from '../src/workFocus.js';

test('own queue matches assignment and does not infer an unassigned alarm from the lift',()=>{
 const lift={assigned_technician:5};
 assert.equal(mechanicOwns({priority:'NORMAL',assigned_to:null},lift,5),true);
 assert.equal(mechanicOwns({priority:'NORMAL',assigned_to:6},lift,5),false);
 assert.equal(mechanicOwns({priority:'ENTRAPMENT',assigned_to:null},lift,5),false);
 assert.equal(mechanicOwns({priority:'ENTRAPMENT',assigned_to:5},lift,5),true);
 assert.equal(mechanicOwns({priority:'NORMAL'},lift,null),false);
});
test('next step respects permissions and does not imply resuming a stopped lift',()=>{
 assert.equal(nextTicketStep({status:'NEW',can_accept:false}),'');
 assert.equal(nextTicketStep({status:'NEW',can_accept:true}),'К принятию');
 assert.equal(nextTicketStep({status:'IN_PROGRESS',can_complete:true}),'Можно внести результат');
 assert.equal(nextTicketStep({status:'STOPPED',can_complete:true}),'Лифт остановлен');
 assert.equal(openTicket({status:'DONE'}),false);
 assert.equal(openTicket({status:'CANCELED'}),false);
});
test('100% can remain blocked; resolved and informational notes do not block',()=>{
 const lifts=[{id:1,progress:100},{id:2,progress:100},{id:3,progress:65}];
 const needs=[{lift:1,blocking:true,resolved:true},{lift:1,blocking:false,resolved:false},{lift:2,blocking:true,resolved:false}];
 const {general,rows}=commissioningFocus(lifts,needs);
 assert.equal(general.length,0);
 assert.deepEqual(rows.map(({ready,blocked})=>[ready,blocked]),[[true,false],[false,true],[false,false]]);
});
test('an open site blocker covers each lift and never counts as a local reason',()=>{
 const lifts=[{id:1,progress:100},{id:2,progress:75}];
 const {general,rows}=commissioningFocus(lifts,[{lift:null,blocking:true,resolved:false}]);
 assert.equal(general.length,1);
 assert.deepEqual(rows.map(({ready,blocked,local})=>[ready,blocked,local.length]),[[false,true,0],[false,true,0]]);
});
