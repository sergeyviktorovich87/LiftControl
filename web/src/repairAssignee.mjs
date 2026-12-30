export function pinnedRepairMechanic(ticket,elevators,eligible){
 const liftIds=[ticket.elevator,ticket.second_elevator,...(ticket.extra_elevators||[])].filter(Boolean);
 const liftAssignees=liftIds.map(id=>elevators.find(lift=>lift.id===id)?.assigned_technician);
 const [firstAssignee]=liftAssignees;
 return eligible.find(t=>t.id===firstAssignee&&liftAssignees.every(id=>id===firstAssignee));
}
// Prefill only the visible choice; the server still checks permissions on submit.
export function repairAssigneeDefault(ticket,pinned,user,canAssign){
 if(!ticket.assigned_to)return pinned?.id||'';
 if(canAssign===true&&user.role==='MECHANIC'&&user.on_duty===true&&
    user.technician===ticket.assigned_to&&pinned?.active===true&&
    pinned.can_receive_tasks===true&&pinned.id!==ticket.assigned_to)return pinned.id;
 return '';
}
export function repairAssignmentBody(canAssign,selection){return canAssign&&selection?{assigned_to:Number(selection)}:{};}
