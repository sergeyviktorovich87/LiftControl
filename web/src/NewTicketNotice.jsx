import React from 'react';
import {Ticket,X} from 'lucide-react';
import './new-ticket-notice.css';

// Keep the removal deadline aligned with the CSS exit transition.
export const NEW_TICKET_NOTICE_LIFETIME=4260;

export default function NewTicketNotice({notice,onDismiss}){
 return <div className="new-ticket-notice">
  <span className="new-ticket-notice-icon" aria-hidden="true"><Ticket size={19}/></span>
  <div className="new-ticket-notice-copy">
   <strong>Новая заявка №{notice.id}</strong>
   <span>{notice.address?.trim()||'Адрес не указан'}</span>
  </div>
  <button type="button" className="new-ticket-notice-close" aria-label="Скрыть уведомление о заявке" onClick={onDismiss}><X size={20} aria-hidden="true"/></button>
 </div>;
}
