import React,{useEffect,useState} from 'react';
import {createRoot} from 'react-dom/client';
import '../src/styles.css';
import '../src/home-daily.css';
import '../src/appearance.css';
import HomeSeasonalDecoration from '../src/HomeSeasonalDecoration';
import TopbarDuty from '../src/TopbarDuty';
import './home-seasonal-fixture.css';

function Fixture(){
 const [opt,setOpt]=useState({season:'winter',effects:true,suspended:false,scopeKey:'first',alarm:false,dialog:false});
 const [clicked,setClicked]=useState(0);
 useEffect(()=>{window.setSeasonFixture=values=>setOpt(old=>({...old,...values}));},[]);
 return <div className="shell home-shell" data-fixture-scope={opt.scopeKey}>
  <header className="topbar topbar-swipe">
   <button className="hamburger" aria-label="Меню">☰</button><span className="topbar-organization">Мегаполис</span>
   <TopbarDuty user={{organization_id:1,timezone:'Asia/Yakutsk',duty_shift:{technician_name:'Игорь Кантемиров',end:'2099-12-21T00:00:00Z'}}} onOpen={()=>setClicked(n=>n+1)}/>
  </header>
  <main><section className="home-workspace home-daily">
   <div className="page-heading home-heading"><div><h1>Главная</h1><p>Сегодня, 21 декабря</p></div><div className="actions"><button type="button" className="primary daily-create" onClick={()=>setClicked(n=>n+1)}>Новая заявка</button></div></div>
   {opt.alarm&&<button type="button" className="home-alarms">Открытые застревания</button>}
   <div className="home-daily-grid"><article className="daily-main season-test-card"><h2>Заявки за сегодня</h2><p>ул. Северная, 44</p><p>Лифт №2 · Не закрываются двери</p><output>Нажато: {clicked}</output></article><aside className="daily-sidebar"><section className="daily-condition"><button className="daily-condition-heading" type="button">В ремонте · 3</button></section></aside></div>
   {opt.dialog&&<div role="dialog" aria-label="Рабочее окно">Рабочее окно</div>}
  </section></main>
  <HomeSeasonalDecoration {...opt}/>
 </div>;
}
document.documentElement.dataset.theme='dark';
createRoot(document.getElementById('root')).render(<Fixture/>);
