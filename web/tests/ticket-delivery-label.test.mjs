import assert from 'node:assert/strict';
import test from 'node:test';
import {ticketDeliveryLabel} from '../src/ticketDeliveryLabel.mjs';

test('no separate transport recipient does not say the ticket is unassigned',()=>{
 assert.equal(ticketDeliveryLabel('no_recipient'),'Нет отдельного получателя уведомления');
 assert.notEqual(ticketDeliveryLabel('no_recipient'),'Исполнитель не назначен');
 assert.notEqual(ticketDeliveryLabel('received'),ticketDeliveryLabel('read'));
});
