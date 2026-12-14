import React from 'react';
import {Check} from 'lucide-react';
import {AddressPicker,Field} from './components';
import TicketLiftPicker from './TicketLiftPicker';

const emptyLifts={elevator:'',secondElevator:'',extraElevators:[]};

export default function TicketLocation({form,data,setForm,locked=false,originalLocation}){
 const set=(key,value)=>setForm(current=>({...current,[key]:value}));
 const selected=[form.elevator,form.secondElevator,...form.extraElevators].filter(Boolean);
 const lifts=data.elevators.filter(lift=>lift.active&&lift.building===Number(form.building));
 const originalBuilding=originalLocation?.building;
 const buildings=originalBuilding&&form.building===originalBuilding.id&&!data.buildings.some(row=>row.id===originalBuilding.id)
  ?[...data.buildings,originalBuilding]:data.buildings;
 if(originalBuilding?.id===form.building){
  for(const lift of originalLocation.lifts){
   if(selected.includes(lift.id)&&!lifts.some(row=>row.id===lift.id))lifts.push(lift);
  }
 }
 const hints=<div className="ticket-two-fields">
  <Field label="Подъезд, если известен"><input maxLength={50} value={form.entrance_hint} onChange={e=>set('entrance_hint',e.target.value)}/></Field>
  <Field label="Этаж"><input maxLength={30} value={form.floor_hint} onChange={e=>set('floor_hint',e.target.value)}/></Field>
 </div>;
 return <section className="ticket-form-section ticket-location">
  {locked?<p className="ticket-hint">По заявке зафиксирована остановка лифта. Адрес и лифт можно изменить после завершения работ по остановке.</p>:<>
   <div className="ticket-lift-choice" role="group" aria-label="Место заявки">
    <button type="button" aria-pressed={!form.noAddress} onClick={()=>set('noAddress',false)}>По адресу</button>
    <button type="button" aria-pressed={form.noAddress} onClick={()=>setForm(current=>({...current,...emptyLifts,noAddress:true,building:'',unknown:false,entrance_hint:'',floor_hint:''}))}>Без адреса</button>
   </div>
   {form.noAddress?<p className="ticket-hint">Адрес и лифт не требуются.</p>:<>
    <AddressPicker buildings={buildings} value={form.building} label="Адрес дома *" preserveSelection={!!originalLocation} onChange={building=>setForm(current=>({...current,...emptyLifts,building,unknown:false,...(originalLocation?{entrance_hint:'',floor_hint:''}:{})}))}/>
    <div className="ticket-field"><span>Лифт</span><div className="ticket-lift-choice">
     <button type="button" aria-pressed={!form.unknown} onClick={()=>set('unknown',false)}>Выбрать лифт</button>
     <button type="button" aria-pressed={form.unknown} onClick={()=>setForm(current=>({...current,...emptyLifts,unknown:true}))}>{form.unknown&&<Check size={16}/>}Лифт пока неизвестен</button>
    </div></div>
    {form.unknown?<p className="ticket-hint">Лифт можно уточнить позже.</p>:form.building?
     <TicketLiftPicker key={form.building} lifts={lifts} selected={selected} limit={form.priority==='ENTRAPMENT'?1:undefined}
      onChange={ids=>setForm(current=>({...current,elevator:ids[0]||'',secondElevator:ids[1]||'',extraElevators:ids.slice(2)}))}/>:<p className="ticket-hint">Сначала выберите адрес.</p>}
   </>}
  </>}
  {!form.noAddress&&hints}
 </section>;
}
