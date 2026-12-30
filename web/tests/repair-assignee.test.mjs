import test from 'node:test';
import assert from 'node:assert/strict';
import {pinnedRepairMechanic,repairAssigneeDefault,repairAssignmentBody} from '../src/repairAssignee.mjs';
const actor={role:'MECHANIC',on_duty:true,technician:1};
const current={assigned_to:1,elevator:10};
const pinned={id:2,active:true,can_receive_tasks:true}, duty={id:1,active:true,can_receive_tasks:true};
const lifts=[{id:10,assigned_technician:2},{id:11,assigned_technician:2},{id:12,assigned_technician:3},{id:13,assigned_technician:null}];
test('duty transferring own ticket defaults to eligible pinned mechanic',()=>{
 assert.equal(repairAssigneeDefault(current,pinned,actor,true),2);
 assert.equal(pinnedRepairMechanic(current,lifts,[pinned,duty]),pinned);
});
test('existing other assignee, non-duty actor, admin or denied permission unchanged',()=>{
 for(const [t,u,p] of [[{...current,assigned_to:3},actor,true],[current,{...actor,on_duty:false},true],[current,{...actor,role:'ADMIN'},true],[current,actor,false],[current,actor,undefined],[current,{...actor,technician:null},true]])assert.equal(repairAssigneeDefault(t,pinned,u,p),'');
});
test('inactive/ineligible/missing pinned and self do not default',()=>{
 for(const p of [undefined,null,{...pinned,active:false},{...pinned,can_receive_tasks:false},{...pinned,can_receive_tasks:undefined},duty])assert.equal(repairAssigneeDefault(current,p,actor,true),'');
});
test('all identified lifts must have same pinned mechanic; unknown or mixed do not prefill',()=>{
 assert.equal(pinnedRepairMechanic({...current,second_elevator:11},lifts,[pinned,duty]),pinned);
 for(const t of [{...current,second_elevator:12},{...current,extra_elevators:[13]},{...current,extra_elevators:[999]}, {elevator:null}, {...current,elevator:99}])assert.equal(pinnedRepairMechanic(t,lifts,[pinned,duty]),undefined);
 assert.equal(pinnedRepairMechanic(current,lifts,[duty]),undefined);
});
test('existing legacy unassigned default is preserved',()=>{
 assert.equal(repairAssigneeDefault({...current,assigned_to:null},pinned,{role:'ADMIN'},true),2);
 assert.equal(repairAssigneeDefault({...current,assigned_to:null},undefined,actor,true),'');
});
test('selecting default, explicit other or keep current generates only intended body',()=>{
 assert.deepEqual(repairAssignmentBody(true,2),{assigned_to:2});
 assert.deepEqual(repairAssignmentBody(true,'3'),{assigned_to:3});
 assert.deepEqual(repairAssignmentBody(true,''),{});
 assert.deepEqual(repairAssignmentBody(false,2),{});
});
