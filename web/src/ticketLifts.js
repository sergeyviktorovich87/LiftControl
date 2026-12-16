export const ticketLiftIds=ticket=>[ticket.elevator,ticket.second_elevator,...(ticket.extra_elevators||[])].filter(Boolean);
export const ticketInOrganization=(ticket,user)=>ticket.organization==null||Number(ticket.organization)===Number(user.organization_id);
