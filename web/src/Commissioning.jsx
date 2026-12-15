import {backNavigation} from './useBackLayer';
import MessageReceipt from './MessageReceipt';
import {DeliveryPanel} from './DeliveryDetails';
import Nameplates from './Nameplates';
import CommissioningLiftDetail from './CommissioningLiftDetail';
import CommissioningIssues from './CommissioningIssues';
import CommissioningReport from './CommissioningReport';
import CommissioningForms from './CommissioningForms';
import CommissioningExpenses,{CommissioningPhotos} from './CommissioningExpenses';
import {useCommissioningRoute,commissioningRoute} from './commissioningRoute';
import {useLiveRefresh} from './liveRefresh';
import {MAX_FILE_BYTES,MAX_MULTIPART_FILES} from './uploadLimits';
import React,{useEffect,useRef,useState} from 'react';
import {Plus,Search,ChevronRight,ArrowLeft,MessageSquare,Users,RefreshCw,TriangleAlert,Ellipsis,Clock3,Receipt,CheckCheck} from 'lucide-react';
import {api,record} from './api';
import {Dialog,Field} from './components';
import {prepareImages} from './imageCompression';
import './commissioning.css';
import {commissioningFocus} from './workFocus';
const tabs=[['lifts','Лифты'],['work','По объекту']];
const plural=new Intl.PluralRules('ru');
const countLabel=(count,forms)=>count+' '+forms[plural.select(count)];
const liftCount=count=>count?countLabel(count,{one:'лифт',few:'лифта',many:'лифтов'}):'Без лифтов';
const remarks=count=>countLabel(count,{one:'замечание',few:'замечания',many:'замечаний'});
const blockers=count=>countLabel(count,{one:'препятствие',few:'препятствия',many:'препятствий'});
const address=value=>/^(?:нет(?: адреса)?|[-–—])?$/iu.test(value?.trim()||'')?'':value.trim();
function Actions({children}){
 return <details className="comm-actions"><summary aria-label="Ещё"><Ellipsis size={20}/></summary><div onClick={event=>{if(event.target.closest('button'))event.currentTarget.parentElement.open=false;}}>{children}</div></details>;
}
const forms=new Set(['project','lift','edit-project','edit-lift','expense','expense-request','need','extra','request','archive']);
const percent=value=>Math.max(0,Math.min(100,Number(value)||0));
const amount=value=>Number(value||0).toLocaleString('ru-RU',{style:'currency',currency:'RUB'});
function Meter({value,label}){return <div className="comm-meter" role="progressbar" aria-label={label} aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent(value)}><span style={{width:percent(value)+'%'}}/></div>;}
const naturalOrder=new Intl.Collator('ru',{numeric:true});
function entranceGroups(rows){
 const groups=new Map();
 if(!rows.length||rows.length>8)return null;
 for(const row of rows){
  const pair=row.lift.label.trim().match(/^под[ъь]?езд\s*(\d+)\s*\(?(левый|правый)\)?$/iu);
  if(!pair)return null;
  const label=pair[2].toLocaleLowerCase('ru'),group=groups.get(pair[1])||[];
  if(group.some(item=>item.label===label))return null;
  group.push({...row,label});
  groups.set(pair[1],group);
 }
 return [...groups].sort(([first],[second])=>naturalOrder.compare(first,second));
}
function Empty({children}){return <p className="comm-empty">{children}</p>;}
export default function Commissioning({user,initialProject,onProjectOpened,onOpenChat,chatCount=0}){
 const [route,go,close]=useCommissioningRoute();
 const [projects,setProjects]=useState([]),[selected,setSelected]=useState(null),[loaded,setLoaded]=useState(false),[opening,setOpening]=useState(false);
 const [error,setError]=useState(''),[notice,setNotice]=useState(''),[busy,setBusy]=useState(false),[query,setQuery]=useState(''),[liftQuery,setLiftQuery]=useState(''),[liftFilter,setLiftFilter]=useState('all'),[archive,setArchive]=useState(false),[projectFilter,setProjectFilter]=useState('all');
 const [deliveryProject,setDeliveryProject]=useState(null);
 const [members,setMembers]=useState([]),[membersError,setMembersError]=useState(''),[assignment,setAssignment]=useState({}),[,renderDrafts]=useState(0);
 const activeRequest=useRef(0),working=useRef(false),drafts=useRef(new Map()),lastLift=useRef(new Map()),expenses=useRef(new Map());
 const canManage=selected?.can_manage??user.can_manage_access;
 const project=selected?.id===route.project?selected:null;
 const lifts=project?.lifts||[],editable=lifts.filter(l=>l.can_edit);
 const focus=commissioningFocus(lifts,project?.needs||[]);
 const filterRows=(row,id)=>id==='blocked'?row.blocked:id==='pending'?Number(row.lift.progress)<100:id==='ready'?row.ready:id==='mine'?row.lift.can_edit:true;
 const shortQuery=liftQuery.trim().toLocaleLowerCase('ru');
 const sortedRows=[...focus.rows].sort((a,b)=>naturalOrder.compare(a.lift.label,b.lift.label));
 const visibleLifts=sortedRows.filter(row=>filterRows(row,liftFilter)&&[row.lift.label,row.lift.factory_number,
  ...row.lift.assignees.map(a=>a.name),...row.local.map(n=>n.description)].join(' ').toLocaleLowerCase('ru').includes(shortQuery));
 const grouped=entranceGroups(sortedRows);
 const groups=grouped?entranceGroups(visibleLifts):null;
 const chosen=lifts.find(l=>l.id===route.lift);
 const openNeeds=(project?.needs||[]).filter(n=>!n.resolved);
 const projectBlockers=openNeeds.filter(n=>n.blocking).length;
 const projectRemarks=openNeeds.length-projectBlockers;
 const nameplateLift=route.lift?chosen?.can_view_nameplates?chosen:null:
  lifts.find(l=>l.id===lastLift.current.get(project?.id)&&l.can_view_nameplates)||lifts.find(l=>l.can_view_nameplates);
 const search=query.trim().toLocaleLowerCase('ru');
 const visibleProjects=projects.filter(p=>(archive||!p.archived)&&
  (projectFilter==='all'||(projectFilter==='blocked'?p.blocking_count:p.pending_expense_count)>0)&&
  [p.name,address(p.address)].join(' ').toLocaleLowerCase('ru').includes(search));
 const buckets=[['all','Все лифты'],['blocked','Препятствия'],['pending','Ниже 100%'],['ready','100% без препятствий'],
  ...(!canManage&&editable.length?[['mine','Мои']]:[])];
 const locked=!!project?.archived;
 const canWrite=!!project&&!locked&&(project.can_write??(canManage||editable.length>0));
 const date=value=>new Date(value).toLocaleString('ru-RU',{timeZone:user.timezone,dateStyle:'short',timeStyle:'short'});
 const base=id=>'/project/'+id;
 const liftPath=id=>base(route.project)+'/lift/'+id;
 const tabPath=(tab=route.tab)=>project?base(project.id)+(route.lift?'/lift/'+route.lift:'')+(tab==='lifts'?'':'/tab/'+tab):'';
 const newAction=kind=>{setError('');go(tabPath()+'/action/'+kind);};
 const backFromAction=()=>{if(!working.current){setError('');if(backNavigation.back())return;close(tabPath());}};
 useEffect(()=>{const abort=new AbortController();setLoaded(false);setProjects([]);api('commissioning/',{signal:abort.signal}).then(rows=>{if(!abort.signal.aborted){setProjects(rows);setLoaded(true);}}).catch(e=>{if(!abort.signal.aborted){setError(e.message);setLoaded(true);}});return()=>abort.abort();},[user.organization_id]);
 useEffect(()=>{if(initialProject){go(base(initialProject),true);onProjectOpened?.();}},[initialProject,user.organization_id]);
 useEffect(()=>{
  const abort=new AbortController(),serial=++activeRequest.current;setError('');setLiftQuery('');setLiftFilter('all');setDeliveryProject(null);
  if(!route.project){setSelected(null);setOpening(false);return()=>abort.abort();}
  setOpening(true);setSelected(null);
  api('commissioning/'+route.project+'/',{signal:abort.signal}).then(value=>{if(!abort.signal.aborted&&serial===activeRequest.current){setSelected(value);setOpening(false);}}).catch(e=>{if(!abort.signal.aborted){setError(e.message);setOpening(false);}});
  return()=>abort.abort();
 },[route.project,user.organization_id]);
 useEffect(()=>{window.scrollTo({top:0});},[route.project,route.lift,route.tab]);
 async function refresh(signal){
  const id=commissioningRoute().project;
  const [list,detail]=await Promise.all([api('commissioning/',{signal}),id?api('commissioning/'+id+'/',{signal}):null]);
  if(signal?.aborted)return;
  setProjects(list);setLoaded(true);if(detail&&commissioningRoute().project===detail.id)setSelected(detail);
 }
 useLiveRefresh(signal=>working.current||route.action?null:refresh(signal),user.organization_id+':'+route.project,true,15000);
 async function run(kind,action,after){
  if(working.current)return false;working.current=true;setBusy(true);setError('');
  try{
   const result=await action();
   record('commissioning',kind,'ok');after?.(result);
   try{await refresh();}catch(e){record('commissioning','refresh',e.status||'network');setNotice('Сохранено. Не удалось обновить экран.');}
   return true;
  }
  catch(e){setError(e.message||String(e));record('commissioning',kind,e.status||'error');return false;}
  finally{working.current=false;setBusy(false);}
 }
 const post=(path,body)=>api(path,{method:'POST',body});
 const patch=(path,body)=>api(path,{method:'PATCH',body});
 async function loadMembers(){setMembersError('');try{setMembers(await api('commissioning/assignees/'));}catch(e){setMembersError(e.message);}}
 const participants=()=>{newAction('members');loadMembers();};
 const openLift=lift=>{lastLift.current.set(project.id,lift.id);go(base(project.id)+'/lift/'+lift.id);};
 const startReport=lift=>{
  if(!lift?.can_edit||locked)return;
  const key=project.id+':'+lift.id;
  if(!drafts.current.has(key))drafts.current.set(key,{progress:lift.progress,baseProgress:lift.progress,revision:lift.revision,description:'',photos:[]});
  setError('');if(route.lift!==lift.id)go(base(project.id)+'/lift/'+lift.id);go(base(project.id)+'/lift/'+lift.id+'/action/report');
 };
 const reportLift=route.action==='report'?lifts.find(l=>l.id===route.lift):null;
 const reportKey=project?.id+':'+reportLift?.id;
 const draft=reportLift?(drafts.current.get(reportKey)||{progress:reportLift.progress,baseProgress:reportLift.progress,revision:reportLift.revision,description:'',photos:[]}):null;
 const updateDraft=value=>{drafts.current.set(reportKey,value);renderDrafts(n=>n+1);};
 const saveReport=()=>run('report',async()=>{
  if(!reportLift?.can_edit||locked)throw Error('Нет права изменять этот лифт.');
  const fields={progress:Number(draft.progress),revision:draft.revision,description:draft.description.trim()},photos=draft.photos||[];
  if(photos.length>MAX_MULTIPART_FILES||photos.some(f=>f.size>MAX_FILE_BYTES))throw Error('До 5 фотографий по 100 МБ.');
  let body=fields;
  if(photos.length){const images=await prepareImages(photos);body=new FormData();for(const [key,value]of Object.entries(fields))body.append(key,value);images.forEach(file=>body.append('photos',file));}
  await post(`commissioning/${project.id}/lifts/${reportLift.id}/progress/`,body);
 },()=>{drafts.current.delete(reportKey);setNotice('Отчёт сохранён');if(commissioningRoute().action==='report')close(base(project.id)+'/lift/'+reportLift.id);});
 const reloadReport=async()=>{if(busy)return;setBusy(true);try{const detail=await api('commissioning/'+project.id+'/'),fresh=detail.lifts.find(l=>l.id===reportLift.id);setSelected(detail);if(fresh?.can_edit){updateDraft({...draft,baseProgress:fresh.progress,revision:fresh.revision});setError('');}else setError('Назначение изменилось. Отчёт доступен только вашему лифту.');}catch(e){setError(e.message);}finally{setBusy(false);}};
 const projectHistory=lifts.flatMap(l=>(l.history||[]).map(h=>({...h,lift:l.label,liftId:l.id}))).sort((a,b)=>+new Date(b.created_at)-+new Date(a.created_at));
 const chat=<>{onOpenChat&&!(user.can_commissioning&&user.notification_counts_api===1)&&<button type="button" className="icon-button" aria-label="Открыть чат наладчиков" title="Чат наладчиков" onClick={onOpenChat}><MessageSquare size={19}/>{chatCount>0&&<span className="unread-count">{chatCount>99?'99+':chatCount}</span>}</button>}</>;
 const activeForms=route.action&&forms.has(route.action);
 const authorization=route.authorization?project?.expense_requests?.find(row=>row.id===route.authorization&&row.is_author&&row.status==='APPROVED'&&!row.actual_expense):null;
 const expenseKey=`${project?.id}:${route.lift||''}:${route.authorization||''}`;
 const editableCard=route.action==='edit-project'?!route.lift:route.action==='edit-lift'&&!!chosen;
 const writable=route.action==='project'?!!user.can_manage_access:!!project&&!locked&&(['edit-project','edit-lift'].includes(route.action)?canManage&&editableCard:['lift','archive'].includes(route.action)?canManage:['expense','expense-request'].includes(route.action)?!canManage&&canWrite&&(!route.lift||!!chosen?.can_edit)&&(!route.authorization||!!authorization):canWrite&&(!route.lift||canManage||lifts.some(l=>l.id===route.lift&&l.can_edit)));
 if(route.action==='expense'&&project&&!expenses.current.has(expenseKey))expenses.current.set(expenseKey,{});
 const changeTab=tab=>{setError('');go(base(project.id)+(tab==='lifts'?'':'/tab/'+tab));};
 const liftAction=(lift,kind)=>{setError('');lastLift.current.set(project.id,lift.id);go(base(project.id)+'/lift/'+lift.id+'/action/'+kind);};
 const resolveNeed=id=>run('need-resolve',()=>post(`commissioning/${project.id}/needs/${id}/resolve/`,{}));
 const reportResolution=id=>run('need-report-resolution',()=>post(`commissioning/${project.id}/needs/${id}/report-resolution/`,{}));
 const decideExpense=(id,approve)=>run('expense-request-decision',()=>post(`commissioning/${project.id}/expense-requests/${id}/decision/`,{approve}));
 const reimburse=id=>run('reimburse',()=>post(`commissioning/${project.id}/expenses/${id}/reimburse/`,{}));
 const openExpense=row=>row?go(tabPath()+'/authorization/'+row.id+'/action/expense'):newAction('expense');
 const setBlockedFilter=()=>{setLiftQuery('');setLiftFilter('blocked');if(route.tab!=='lifts')changeTab('lifts');};
 const decideExtra=(id,approve)=>run(approve?'extra-approve':'extra-reject',()=>post(`commissioning/${project.id}/extra-work/${id}/decision/`,{approve}));
 const reportView=lift=><CommissioningLiftDetail key={lift.id} user={user} project={project} lift={lift} actions={canManage&&!locked&&<Actions><button onClick={()=>liftAction(lift,'edit-lift')}>Редактировать лифт</button></Actions>} canManage={canManage} locked={locked} busy={busy} date={date} onReport={()=>startReport(lift)} onAction={kind=>liftAction(lift,kind)} onResolve={resolveNeed} onReportResolution={reportResolution} onDecision={decideExtra} onExpenses={()=>go(liftPath(lift.id)+'/tab/expenses')} onNameplates={()=>go(liftPath(lift.id)+'/tab/nameplates')}/>;
 const liftRow=({lift:l,local,blocked,label,hideAssignee},card=false)=>{
  const other=openNeeds.filter(n=>n.lift===l.id&&!n.blocking);
  const attention=local[0]?.description||(blocked?'Общее препятствие объекта':other[0]?.description);
  return <button key={l.id} className={card?'comm-lift-tile'+(label==='правый'?' comm-right-lift':''):'comm-lift-row'} onClick={()=>openLift(l)}>
   <span className="comm-lift-copy"><b>{label?label[0].toLocaleUpperCase('ru')+label.slice(1):l.label}</b>
   {!hideAssignee&&l.assignees.length>0&&<small>{l.assignees.map(a=>a.name).join(', ')}</small>}
   {attention&&<small className="comm-lift-blocker">● {liftFilter==='blocked'&&local.length?'Мешает: ':''}{attention}{local.length+other.length>1?' · ещё '+(local.length+other.length-1):''}</small>}</span>
   <span className="comm-lift-percent">{l.progress}%</span><ChevronRight size={17} aria-hidden="true"/>
  </button>;
 };
 return <div className={'commissioning comm-workspace '+(route.action?'comm-dialog-open ':'')+(route.action==='report'?'comm-report-open':'')}>
  {notice&&<p role="status" className="comm-notice">{notice}</p>}{error&&(!route.action||!project&&route.action!=='project')&&<p className="error" role="alert">{error}</p>}
  {!route.project&&<>
   <header className="comm-screen-heading"><h1>Пусконаладка</h1><div className="actions">{chat}<Actions>
    <label className="comm-checkbox"><input type="checkbox" checked={archive} onChange={e=>setArchive(e.target.checked)}/>Показывать архив</label>
    <button disabled={busy} onClick={()=>run('refresh',()=>refresh())}><RefreshCw size={17}/>Обновить объекты</button>
   </Actions></div></header>
   <div className="comm-toolbar"><label className="comm-search"><Search size={18}/><input type="search" aria-label="Поиск объекта наладки" placeholder="Название или адрес" value={query} onChange={e=>setQuery(e.target.value)}/></label>
    {user.can_manage_access&&<button className="primary" onClick={()=>newAction('project')}><Plus size={17}/>Добавить объект</button>}
   </div>
   <div className="comm-toolbar comm-project-filters"><select aria-label="Фильтр объектов" value={projectFilter} onChange={event=>setProjectFilter(event.target.value)}><option value="all">Все объекты</option><option value="blocked">С препятствиями</option><option value="expenses">Расходы на согласовании</option></select></div>
   <h2 className="comm-list-title">Объекты</h2>
   {!loaded?<p role="status">Загрузка объектов…</p>:visibleProjects.length?<div className="comm-projects">{visibleProjects.map(p=><button className="comm-project-row" key={p.id} onClick={()=>go(base(p.id))}>
    <span><b>{p.name}</b><small>{[address(p.address),liftCount(p.lift_count),p.archived?'Архив':''].filter(Boolean).join(' · ')}</small></span>
    <span className="comm-project-progress"><b>{p.lift_count?p.progress+'%':'—'}</b></span><ChevronRight size={18} aria-hidden="true"/>
   </button>)}</div>:<Empty>Объекты не найдены.</Empty>}
  </>}
  {route.project&&<>
   <button className="comm-back" onClick={()=>go(route.lift?(route.tab!=='lifts'?liftPath(route.lift):base(route.project)):route.tab==='lifts'||route.tab==='work'?'':base(route.project)+'/tab/work')}>
    <ArrowLeft size={17}/>{route.lift?route.tab!=='lifts'?'К лифту':'К списку лифтов':['expenses','history','nameplates'].includes(route.tab)?'По объекту':'Все объекты'}
   </button>
   {opening&&<p role="status">Загрузка объекта…</p>}{project&&<>
   {!route.lift&&<>
    <header className="comm-screen-heading"><div><h1>{project.name}</h1>{address(project.address)&&<p>{address(project.address)}</p>}</div><div className="actions">{chat}<Actions>
     {canManage&&!locked&&<button onClick={()=>newAction('edit-project')}>Редактировать объект</button>}
     <button disabled={busy} onClick={()=>run('refresh',()=>refresh())}><RefreshCw size={16}/>Обновить объект</button>
     <button onClick={()=>setDeliveryProject(project.id)}><CheckCheck size={16}/>Доставка событий объекта</button>
     {canManage&&!locked&&<button className="comm-quiet-danger" onClick={()=>newAction('archive')}>Архивировать объект</button>}
    </Actions></div></header>
    {project.notes&&<details className="comm-card-notes"><summary>Информация об объекте</summary><p>{project.notes}</p></details>}
    <div className="comm-overview">
     {projectBlockers>0&&<button onClick={setBlockedFilter}><span>Препятствия</span><strong>{projectBlockers}</strong></button>}
     {Number(project.pending_expense_amount)>0&&<button onClick={()=>changeTab('expenses')}><span>К согласованию</span><strong>{amount(project.pending_expense_amount)}</strong></button>}
    </div>
    {!projectBlockers&&!Number(project.pending_expense_amount)&&lifts.length>0&&<div className="comm-compact-progress"><span>Пусконаладка</span><strong>{project.progress}%</strong><Meter value={project.progress} label="Пусконаладка объекта"/></div>}
    {projectRemarks>0&&<p className="comm-issue-summary"><TriangleAlert size={16}/>{remarks(projectRemarks)}</p>}
   </>}
   {locked&&<p className="notice">Архив: изменения запрещены, история сохранена.</p>}
   {!locked&&!canManage&&!canWrite&&<p className="comm-access-note">Только просмотр: вам не назначены лифты на этом объекте.</p>}
   {!route.lift&&<div className="comm-tabs comm-main-tabs" role="tablist" aria-label="Разделы объекта">{tabs.map(([id,title])=><button key={id} type="button" role="tab" aria-label={title} aria-selected={id==='lifts'?route.tab==='lifts':route.tab!=='lifts'} onClick={()=>changeTab(id)}>{title}{id==='lifts'&&<small>{lifts.length}</small>}</button>)}</div>}
   {route.tab==='lifts'&&(route.lift?<section className="comm-lift-detail comm-detail-page">{chosen?reportView(chosen):<Empty>Лифт не найден.</Empty>}</section>:<section className="comm-lift-list">
     {focus.general.length>0&&<button type="button" className="comm-site-blockers" onClick={()=>changeTab('work')}><TriangleAlert size={17} aria-hidden="true"/><span><b>Общие препятствия · {focus.general.length}</b><small>{focus.general[0].description}</small></span><ChevronRight size={16} aria-hidden="true"/></button>}
     {(lifts.length>6||(!grouped&&lifts.length>1)||liftFilter!=='all'||liftQuery)&&<>
      <div className="comm-toolbar comm-lift-controls"><label className="comm-search"><Search size={17}/><input type="search" aria-label="Найти лифт наладки" placeholder="Номер лифта" value={liftQuery} onChange={e=>setLiftQuery(e.target.value)}/></label>
       <select aria-label="Фильтр готовности лифтов" value={liftFilter} onChange={event=>setLiftFilter(event.target.value)}>{buckets.map(([id,label])=><option key={id} value={id}>{label}</option>)}</select>
      </div>
      {liftFilter==='ready'&&<p className="comm-filter-hint">100% по отчётам не означает, что лифт сдан.</p>}
     </>}
     {groups?groups.map(([id,rows])=>{
      const names=rows.map(({lift})=>lift.assignees.map(a=>a.name).join(', '));
      const shared=names.length===2&&names[0]===names[1]?names[0]:'';
      return <section className="comm-entrance" key={id}><header><h3>Подъезд {id}</h3>{shared&&<small>{shared}</small>}</header><div>{[...rows].sort((a,b)=>naturalOrder.compare(a.label,b.label)).map(row=>liftRow({...row,hideAssignee:!!shared},true))}</div></section>;
     }):
      visibleLifts.length>0&&<div className="comm-projects">{visibleLifts.map(row=>liftRow(row))}</div>}
     {!lifts.length?<Empty>Лифты ещё не добавлены.</Empty>:!visibleLifts.length&&<div className="comm-no-match"><Empty>Нет лифтов по выбранному фильтру или поиску.</Empty><button type="button" onClick={()=>{setLiftQuery('');setLiftFilter('all');}}>Показать все лифты</button></div>}
     <div className="comm-list-actions">
      {canWrite&&<button onClick={()=>newAction(canManage?'lift':'request')}><Plus size={16}/>{canManage?'Добавить лифт':'Запросить лифт'}</button>}
      {project.lift_requests.some(r=>r.status==='PENDING')&&<button onClick={()=>newAction('requests')}>Запросы новых лифтов · {project.lift_requests.filter(r=>r.status==='PENDING').length}</button>}
     </div>
    </section>)}
   {route.tab==='work'&&<>
    <div className="comm-projects comm-links">
     {canManage&&<button onClick={participants}><Users size={18}/>Участники<ChevronRight size={17}/></button>}
     <button onClick={()=>changeTab('expenses')}><Receipt size={18}/>Расходы<ChevronRight size={17}/></button>
     <button onClick={()=>changeTab('history')}><Clock3 size={18}/>История объекта<ChevronRight size={17}/></button>
    </div>
    <section className="comm-section comm-project-issues"><h2>Общие вопросы объекта</h2><p className="comm-inline-empty">Пусконаладка · {lifts.length?project.progress+'%':'—'}</p><CommissioningIssues user={user} needs={project.needs.filter(n=>!n.lift)} extras={project.extras.filter(w=>!w.lift)} canManage={canManage} canAdd={canWrite} locked={locked} busy={busy} onAction={newAction} onResolve={resolveNeed} onReportResolution={reportResolution} onDecision={decideExtra}/></section>
   </>}
   {route.tab==='expenses'&&(!route.lift||chosen)&&<CommissioningExpenses project={project} user={user} lift={chosen}
    canWrite={canWrite&&(!chosen||chosen.can_edit)} locked={locked} busy={busy} date={date}
    onRequest={()=>newAction('expense-request')} onExpense={openExpense} onDecision={decideExpense} onReimburse={reimburse}/>}
   {route.tab==='nameplates'&&<section className="comm-section">
    <h2>Шильдики{route.lift&&chosen?' · '+chosen.label:''}</h2>
    {!route.lift&&nameplateLift&&<Field label="Лифт для шильдиков"><select value={nameplateLift.id} onChange={e=>{lastLift.current.set(project.id,Number(e.target.value));renderDrafts(n=>n+1);}}>{lifts.filter(l=>l.can_view_nameplates).map(l=><option key={l.id} value={l.id}>{l.label}</option>)}</select></Field>}
    {nameplateLift?<Nameplates key={project.id+':'+nameplateLift.id} project={project.id} lift={nameplateLift} archived={locked}/>:<Empty>Шильдики доступны по назначенным лифтам.</Empty>}
   </section>}
   {route.tab==='history'&&<section className="comm-section"><h2>История объекта</h2>{projectHistory.map(h=><article className="comm-history-row" key={h.liftId+':'+h.id}><header><b>{h.lift}</b><span className="comm-change">{h.before}% → {h.after}%</span></header><small>{date(h.created_at)} · {h.author}</small><p>{h.description}</p><CommissioningPhotos photos={h.photos}/></article>)}{!projectHistory.length&&<Empty>Отчётов пока нет.</Empty>}</section>}
   {deliveryProject===project.id&&<DeliveryPanel key={project.id} target="commissioning" id={project.id} user={user} onClose={()=>setDeliveryProject(null)}/>}
  </>}</>}
  {route.action==='report'&&project&&(reportLift?.can_edit&&!locked?<CommissioningReport project={project} lift={reportLift} draft={draft} onDraft={updateDraft} onSave={saveReport} onClose={backFromAction} onReload={reloadReport} busy={busy} error={error}/>:<Dialog routeManaged={!!history.state?.commissioning} title="Отчёт недоступен" onClose={backFromAction}><p>Добавлять отчёт можно только по своему действующему назначению.</p></Dialog>)}
  {activeForms&&writable&&<CommissioningForms key={route.action+':'+expenseKey} kind={route.action} project={project} user={user} initialLift={route.lift} authorization={authorization} busy={busy} error={error} pending={route.action==='expense'?expenses.current.get(expenseKey):undefined} onClose={backFromAction} onSubmit={action=>run(route.action,()=>action(post,patch),result=>{if(route.action==='expense')expenses.current.delete(expenseKey);if(route.action==='project')go(base(result.id),true);else if(commissioningRoute().action===route.action)close(tabPath());setNotice('Изменения сохранены');})}/>}
  {activeForms&&!writable&&!opening&&<Dialog routeManaged={!!history.state?.commissioning} title="Изменения недоступны" onClose={backFromAction}><p>Проверьте права доступа и состояние объекта.</p></Dialog>}
  {route.action==='members'&&project&&canManage&&<Dialog routeManaged={!!history.state?.commissioning} title="Участники объекта" onClose={backFromAction} wide><div className="comm-members">{membersError&&<p className="error" role="alert">{membersError}<button onClick={loadMembers}>Повторить</button></p>}{error&&<p className="error" role="alert">{error}</p>}{lifts.map(l=>{const available=members.filter(m=>!m.can_commissioning||!l.assignees.some(a=>a.user===m.user)),member=available.find(m=>String(m.user)===assignment[l.id]);return <section key={l.id}><h3>{l.label}</h3>{l.assignees.map(a=><div className="comm-record" key={a.user}><span>{a.name}</span>{!locked&&<button disabled={busy} onClick={()=>run('unassign',()=>post(`commissioning/${project.id}/lifts/${l.id}/assign/`,{user:a.user,active:false}))}>Снять назначение</button>}</div>)}{!locked&&<div className="comm-assignment"><select aria-label={'Исполнитель · '+l.label} value={assignment[l.id]||''} disabled={busy} onChange={e=>setAssignment(prev=>({...prev,[l.id]:e.target.value}))}><option value="">Выберите исполнителя</option>{available.map(m=><option key={m.user} value={m.user}>{m.name}{!m.can_commissioning?' · без роли наладчика':''}</option>)}</select><button disabled={busy||!member} onClick={()=>run('assign',()=>post(`commissioning/${project.id}/lifts/${l.id}/assign/`,{user:member.user,grant_commissioning:!member.can_commissioning}),()=>{setAssignment(prev=>({...prev,[l.id]:''}));loadMembers();})}>{member&&!member.can_commissioning?'Выдать роль и назначить':'Назначить'}</button></div>}</section>;})}</div></Dialog>}
  {route.action==='requests'&&project&&<Dialog routeManaged={!!history.state?.commissioning} title="Запросы новых лифтов" onClose={backFromAction}><div className="comm-requests">{project.lift_requests.map(r=><MessageReceipt as="article" className="comm-record" key={r.id} user={user} target="commissioning_action" ids={r.receipt_events||[]}><div><b>{r.label}</b><small>{{PENDING:'Ожидает решения',APPROVED:'Одобрен',REJECTED:'Отклонён'}[r.status]||r.status}</small></div>{canManage&&r.status==='PENDING'&&!locked&&<div className="actions"><button disabled={busy} onClick={()=>run('lift-approve',()=>post(`commissioning/${project.id}/lift-requests/${r.id}/decision/`,{approve:true}))}>Одобрить</button><button disabled={busy} onClick={()=>run('lift-reject',()=>post(`commissioning/${project.id}/lift-requests/${r.id}/decision/`,{approve:false}))}>Отклонить</button></div>}</MessageReceipt>)}{error&&<p className="error" role="alert">{error}</p>}</div></Dialog>}
 </div>;
}
