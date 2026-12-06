const terminal = new Set(['DONE', 'CANCELED']);
export const openTicket = ticket => !terminal.has(ticket.status);

export function mechanicOwns(ticket, lift, technician) {
  if (!technician) return false;
  // Keep ownership consistent with Ticket.responsible_id: an unassigned
  // entrapment or a two-lift ticket uses explicit assignment.
  const assigned = ticket.assigned_to ?? (ticket.priority === 'ENTRAPMENT' || ticket.second_elevator ? null : lift?.assigned_technician);
  return assigned != null && Number(assigned) === Number(technician);
}

export function nextTicketStep(ticket) {
  if (!openTicket(ticket)) return '';
  if (ticket.status === 'NEW' && ticket.can_accept === true) return 'К принятию';
  if (ticket.status === 'IN_PROGRESS' && ticket.can_complete === true) return 'Можно внести результат';
  if (ticket.status === 'STOPPED') return 'Лифт остановлен';
  if (ticket.status === 'LONG_REPAIR') return 'Длительный ремонт';
  return '';
}

export function commissioningFocus(lifts, needs) {
  const general = [];
  const byLift = new Map();
  for (const need of needs) {
    if (!need.blocking || need.resolved) continue;
    if (need.lift == null) general.push(need);
    else {
      const list = byLift.get(need.lift) || [];
      list.push(need);
      byLift.set(need.lift, list);
    }
  }
  const rows = lifts.map(lift => {
    const local = byLift.get(lift.id) || [];
    const blocked = local.length > 0 || general.length > 0;
    return {
      lift, local, blocked, ready: !blocked && Number(lift.progress) === 100,
    };
  });
  return {general, rows};
}
