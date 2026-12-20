const transportLabels = Object.freeze({
 pending:'Ожидает подтверждения доставки',
 no_recipient:'Нет отдельного получателя уведомления',
 received:'✓✓ Доставлено на устройство',
 read:'✓✓ Прочитано механиком',
 unconfirmed:'Нет подтверждения доставки',
});

export const ticketDeliveryLabel = state => transportLabels[state];
