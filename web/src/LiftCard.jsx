import {canAccessDocumentation,canAccessWarehouse} from './workspaceAccess.mjs';
import {ticketInOrganization,ticketLiftIds} from './ticketLifts';
import React,{useState} from 'react';
import {BookOpen,CalendarDays,Camera,ChevronRight,ClipboardList,FileText,Folder,Package,Phone,Plus,Settings,Wrench} from 'lucide-react';
import {api,PREVIEW} from './api';
import {Badge,Dialog} from './components';
import {entranceLabel,LiftInspections} from './LiftDocuments';
import Documentation from './Documentation';
import MaintenanceJournal from './MaintenanceJournal';
import MediaLibrary from './MediaLibrary';
import {WarehouseHistory} from './Warehouse';
import './lift-card.css';
const titles={overview:'Карточка лифта',tickets:'Заявки',service:'Обслуживание',plan:'План ТО',journal:'Журнал ТО',documents:'Документы',technical:'Паспорт и инструкции',legal:'Акты, договоры и приказы',inspections:'Освидетельствование',media:'Фото и видео',stock:'Установленные запчасти',passport:'Паспорт лифта'};
const fmt=value=>value?value.split('-').reverse().join('.'):'Не назначено';
function registrationText(value, zone){
 const stamp=Date.parse(value);
 if(!Number.isFinite(stamp))return '';
 const format=timeZone=>new Intl.DateTimeFormat('ru-RU',{timeZone,year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).format(stamp);
 try{return format(zone||'Asia/Chita');}catch{return format('Asia/Chita');}
}
const normalizeTicketSummary=value=>String(value??'').trim().replace(/\s+/gu,' ').toLocaleLowerCase('ru-RU');
function LiftTicketRow({ticket,zone,onOpen}){
 const differingDescription=normalizeTicketSummary(ticket.description)&&normalizeTicketSummary(ticket.description)!==normalizeTicketSummary(ticket.title);
 const entrapment=ticket.priority==='ENTRAPMENT';
 const finished=['DONE','CANCELED'].includes(ticket.status);
 return <button className="list-row lift-ticket" type="button" onClick={()=>onOpen('tickets',ticket)}>
   <span className="lift-ticket-copy"><b>#{ticket.id} · {ticket.title}</b><TicketRegistration ticket={ticket} zone={zone}/>{differingDescription&&<small className="lift-ticket-description">{ticket.description}</small>}</span>
   <span className="lift-ticket-state"><Badge value={ticket.status}/>{entrapment&&<span className={'lift-ticket-event'+(finished?'':' is-urgent')}>Застревание</span>}</span>
   <ChevronRight className="lift-ticket-arrow" size={17} aria-hidden="true"/>
 </button>;
}
function TicketRegistration({ticket,zone}){
 const label=registrationText(ticket.created_at,zone);
 return <small>{label?<time dateTime={ticket.created_at}>{label}</time>:'Дата регистрации не указана'}</small>;
}
const maintenanceNames={TO1:'ТО-1',TO2:'ТО-2',REPAIR:'Ремонт',INSPECTION:'Осмотр'};
function MenuRow({icon:Icon,title,description,count,onClick}){
 return <button type="button" className="lift-menu-row" onClick={onClick}><span className="lift-menu-icon"><Icon size={22}/></span><span className="lift-menu-copy"><b>{title}</b><small>{description}</small></span>{count>0&&<span className="lift-menu-count">{count}</span>}<ChevronRight size={20}/></button>;
}
function MaintenancePlan({lift,rows,onEdit}){
 return <>{lift.active&&!lift.deleted_at&&<button type="button" onClick={()=>onEdit('maintenance',{elevator:lift.id,technician:lift.assigned_technician})}><Plus size={17}/>Запланировать работу</button>}{rows.map(row=><button type="button" className="list-row" key={row.id} onClick={()=>onEdit('maintenance',row)}><span><b>{maintenanceNames[row.kind]||row.kind} · {fmt(row.planned_date)}</b><small>{row.technician_name||'Исполнитель не назначен'}</small></span><ChevronRight size={18}/></button>)}{!rows.length&&<p className="empty">Запланированных работ нет.</p>}</>;
}
export default function LiftCard({lift,data,user,onClose,onEdit,onInspectionDateChanged,initialTab,backLabel='Объекты'}){
 const mayDocs=canAccessDocumentation(user),mayWarehouse=canAccessWarehouse(user);
 const allowed=screen=>((!['documents','technical','legal','journal'].includes(screen)||mayDocs)&&(screen!=='stock'||mayWarehouse));
 const initial={ 'lift-files':'legal',documents:'technical'}[initialTab]||initialTab;
 const [screens,setScreens]=useState(['overview',...(initial&&initial!=='overview'&&allowed(initial)?[initial]:[])]),[error,setError]=useState('');
 const open=screen=>allowed(screen)&&setScreens(old=>[...old,screen]);
 const tickets=data.tickets.filter(row=>ticketInOrganization(row,user)&&ticketLiftIds(row).includes(lift.id)),activeTickets=tickets.filter(row=>!['DONE','CANCELED'].includes(row.status));
 const maintenance=data.maintenance.filter(row=>row.elevator===lift.id),person=data.technicians.find(row=>row.id===lift.assigned_technician);
 const urgent=activeTickets.some(row=>row.priority==='ENTRAPMENT');
 const state=lift.deleted_at?'Удалён':!lift.active?'Архив':urgent?'Застревание':lift.stopped_at?'Остановлен':'Работает';
 const passport=[['Учётный номер',lift.inventory_number_missing?'Нет':lift.inventory_number],['Заводской номер',lift.factory_number],['Производитель',lift.manufacturer],['Модель',lift.model],['Остановок',lift.floors],['Этажность здания',lift.building_floors],['Грузоподъёмность',lift.capacity_kg?lift.capacity_kg+' кг':null],['Механик',person?.full_name],...(lift.documentation_tags?[['Теги документации',lift.documentation_tags]]:[])];
 const openJournalSource=async row=>{
  const type=row.source==='ticket'?'tickets':'maintenance';
  try{const item=(type==='tickets'?data.tickets:maintenance).find(entry=>entry.id===row.source_id)||await api(type+'/'+row.source_id+'/');onEdit(type,item);}catch(e){setError(e.message);}
 };
 return screens.filter(allowed).map((screen,index)=><Dialog key={index+':'+screen} title={titles[screen]||titles.overview} className={screen==='inspections'?'lift-card-overlay lift-inspection-overlay':'lift-card-overlay'} hidden={index!==screens.filter(allowed).length-1} wide backLabel={index?(titles[screens[index-1]]||'Карточка лифта'):backLabel} onClose={()=>index?setScreens(old=>old.slice(0,index)):onClose()} confirmChanges={false}>
  {screen==='overview'?<>
   <div className="lift-card-identity"><p>{lift.address}</p><div><h2 className="lift-entrance">{entranceLabel(lift)}</h2><span className={'lift-state '+(urgent?'urgent':lift.stopped_at?'stopped':!lift.active?'archived':'running')}><i/>{state}</span></div><small><span>Учётный номер</span>: {lift.inventory_number_missing?'Нет':lift.inventory_number||'Не указан'}{lift.factory_number?' · Зав. № '+lift.factory_number:''}</small></div>
   {!lift.deleted_at&&lift.active&&(PREVIEW||user.can_create_ticket)&&<button type="button" className="primary lift-new-ticket" onClick={()=>onEdit('tickets',{building:lift.building,elevator:lift.id})}><Plus size={21}/>Новая заявка</button>}
   {lift.stopped_at&&<p className="notice">{lift.stop_reason||'Лифт остановлен. Причина указана в заявках.'}</p>}
   {lift.deleted_at&&<p className="notice">Лифт удалён из объектов. Сохранённая история доступна.</p>}
   <nav className="lift-menu" aria-label="Разделы карточки лифта">
    <MenuRow icon={ClipboardList} title="Заявки" description="Открытые и история" count={activeTickets.length} onClick={()=>open('tickets')}/>
    <MenuRow icon={Wrench} title="Обслуживание" description={mayDocs?"План и журнал ТО":"План ТО"} onClick={()=>open('service')}/>
    {mayDocs&&<MenuRow icon={FileText} title="Документы" description="Акты, паспорт и инструкции" onClick={()=>open('documents')}/>}
    <MenuRow icon={Camera} title="Фото и видео" description="Материалы по лифту" onClick={()=>open('media')}/>
    {mayWarehouse&&user.warehouse_api===1&&<MenuRow icon={Package} title="Установленные запчасти" description="Расходы по заявкам" onClick={()=>open('stock')}/>}
    <MenuRow icon={BookOpen} title="Паспорт лифта" description="Характеристики и оборудование" onClick={()=>open('passport')}/>
   </nav>
   <section className="lift-mechanic"><div><small>Ответственный механик</small><b>{person?.full_name||'Не назначен'}</b></div>{person?.phone&&/^[+\d\s()-]+$/.test(person.phone)&&<a className="button" href={'tel:'+person.phone.replace(/[^+\d]/g,'')} aria-label="Позвонить механику"><Phone size={21}/></a>}</section>
   <button type="button" className="lift-inspection-reminder" aria-label="Освидетельствование" onClick={()=>open('inspections')}><CalendarDays size={24}/><span><b>Освидетельствование</b><small>{lift.next_inspection_on?fmt(lift.next_inspection_on):'Дата не назначена'}</small></span><ChevronRight size={20}/></button>
  </>:<>{screen!=='inspections'&&<p className="lift-screen-context">{lift.address} · {entranceLabel(lift)}</p>}
   {screen==='stock'&&<WarehouseHistory user={user} elevator={lift.id}/>}
   {screen==='tickets'&&<>{!lift.deleted_at&&lift.active&&(PREVIEW||user.can_create_ticket)&&<button type="button" className="primary" onClick={()=>onEdit('tickets',{building:lift.building,elevator:lift.id})}><Plus size={18}/>Новая заявка</button>}{tickets.map(ticket=><LiftTicketRow key={ticket.id} ticket={ticket} zone={user.timezone} onOpen={onEdit}/>)}{!tickets.length&&<p className="empty">Заявок по этому лифту пока нет.</p>}</>}
   {screen==='service'&&<div className="lift-menu"><MenuRow icon={CalendarDays} title="План ТО" description="Предстоящие работы" count={maintenance.filter(row=>!row.completed_at).length} onClick={()=>open('plan')}/>{mayDocs&&<MenuRow icon={ClipboardList} title="Журнал ТО" description="Выполненные работы и печать PDF" onClick={()=>open('journal')}/>}</div>}
   {screen==='documents'&&<><div className="lift-menu"><MenuRow icon={CalendarDays} title="Освидетельствование" description="Дата и акты" onClick={()=>open('inspections')}/><MenuRow icon={BookOpen} title="Паспорт и инструкции" description="Схемы и документация по оборудованию" onClick={()=>open('technical')}/><MenuRow icon={Folder} title="Акты, договоры и приказы" description="Документы, прикреплённые к этому лифту" onClick={()=>open('legal')}/></div><p className="lift-doc-hint">Управление файлами — в разделе «Документы» бокового меню.</p></>}
   {screen==='plan'&&<MaintenancePlan lift={lift} rows={maintenance.filter(row=>!row.completed_at)} onEdit={onEdit}/>}
   {screen==='journal'&&<MaintenanceJournal lift={lift} onOpenSource={openJournalSource}/>}
   {screen==='inspections'&&(mayDocs?<LiftInspections lift={lift} user={user} onDateChanged={onInspectionDateChanged}/>:<p>Следующее освидетельствование: {fmt(lift.next_inspection_on)}</p>)}
   {screen==='media'&&<MediaLibrary user={user} elevator={lift.id} onTicket={id=>onEdit('tickets',data.tickets.find(row=>row.id===id)||{id})}/>}
   {screen==='legal'&&<Documentation user={user} data={data} lift={lift} legal/>}
   {screen==='technical'&&<Documentation user={user} data={data} lift={lift}/>}
   {screen==='passport'&&<><div className="detail-grid">{passport.map(([label,value])=><div key={label}><small>{label}</small><b>{value??'—'}</b></div>)}</div>{lift.notes&&<p className="notice">{lift.notes}</p>}<div className="actions">{user.can_manage&&!lift.deleted_at&&<button type="button" onClick={()=>onEdit('elevators',lift)}><Settings size={17}/>Изменить сведения</button>}{mayWarehouse&&!lift.deleted_at&&<button type="button" onClick={()=>onEdit('parts',{elevator:lift.id})}><Package size={17}/>Нужна запчасть</button>}{user.can_manage_access&&lift.active&&!lift.deleted_at&&<button type="button" onClick={()=>onEdit('archive-elevators',lift)}>Переместить в архив</button>}{user.can_manage_access&&!lift.deleted_at&&<button type="button" className="danger" onClick={()=>onEdit('delete-elevator',lift)}>Удалить лифт</button>}</div></>}
  </>}{error&&<p className="error" role="alert">{error}</p>}
 </Dialog>);
}
