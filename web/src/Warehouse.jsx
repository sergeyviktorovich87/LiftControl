import React,{lazy,Suspense,useCallback,useEffect,useRef,useState} from 'react';
import {ChevronRight,Copy,ImagePlus,MessageSquare,Package,Plus,Printer,ScanLine,Search,Share2,Trash2} from 'lucide-react';
import {api,record} from './api';
import {Dialog,Field} from './components';
import './warehouse.css';

const Scanner=lazy(()=>import('./WarehouseScanner'));
const labels={
  take:'Взять',return:'Вернуть',transfer:'Передать механику',receive:'Принять на склад',issue:'Выдать механику',
  count:'Сверить остаток',reserve:'Зарезервировать',claim:'Получить резерв',release:'Снять резерв',
  install:'Подтвердить установку',
};
const empty={items:[],reservations:[],can_manage:false,can_self_issue:false};
const format=new Intl.NumberFormat('ru-RU');
const pieces=value=>format.format(value)+' шт.';
const path=code=>'warehouse/items/'+code+'/';
const useStockApi=organization=>useCallback((route,options={})=>api(route,{...options,organization}),[organization]);

function Operation({kind,item,extra={},people=[],requests=[],request,onClose,onDone}) {
  const [quantity,setQuantity]=useState(kind==='count'?item.on_hand:1);
  const [target,setTarget]=useState(extra.request??extra.elevator??'');
  const [note,setNote]=useState(''), [busy,setBusy]=useState(false), [error,setError]=useState('');
  const attempt=useRef(null), active=useRef(false);
  const reservation=['claim','release','reserve'].includes(kind);
  const max={take:item.available,issue:item.available,return:item.mine,transfer:item.mine,install:item.mine}[kind]??999999999;
  const save=async event=>{
    event.preventDefault();
    if(active.current)return;
    const body={kind,note};
    if(!reservation)body.quantity=Number(quantity);
    if(reservation)body.request=Number(target);
    if(kind==='issue'||kind==='transfer')body.technician=Number(target);
    if(kind==='count')body.revision=item.revision;
    if(kind==='install')Object.assign(body,{ticket:extra.ticket,elevator:Number(target)});
    const signature=JSON.stringify(body);
    if(attempt.current?.signature!==signature)attempt.current={signature,token:crypto.randomUUID()};
    active.current=true;
    setBusy(true);
    setError('');
    try{
      const result=await request(path(item.code)+'operations/',{method:'POST',body:{...body,token:attempt.current.token}});
      record('warehouse_operation',kind,'ok');
      onDone(result.item);
    }catch(problem){
      record('warehouse_operation',kind,problem.status||'network');
      setError(problem.status?problem.message:'Связь с сервером прервалась. Повторите отправку с теми же данными.');
    }finally{active.current=false;setBusy(false);}
  };
  return <Dialog title={labels[kind]} onClose={onClose} beforeClose={()=>!active.current} confirmChanges={false}>
    <form className="warehouse-form" onSubmit={save}>
      <div className="warehouse-context"><b>{item.name}</b><small>{item.article}</small>
        {kind==='count'&&<small>По учёту {pieces(item.on_hand)} · в резерве {pieces(item.reserved)}</small>}
        {kind==='install'&&<small>Заявка № {extra.ticket} · {extra.liftLabel}</small>}
        {extra.quantity!=null&&<small>Запрос № {extra.request} · {pieces(extra.quantity)}</small>}
      </div>
      {(kind==='issue'||kind==='transfer')&&<Field label={kind==='transfer'?'Кому передать':'Механик'}><select required value={target} onChange={e=>setTarget(e.target.value)}>
        <option value="">Выберите механика</option>{people.map(row=><option key={row.id} value={row.id}>{row.full_name}</option>)}
      </select></Field>}
      {kind==='reserve'&&<Field label="Запрос запчасти"><select required value={target} onChange={e=>setTarget(e.target.value)}>
        <option value="">Выберите запрос</option>{requests.map(row=><option key={row.id} value={row.id}>№ {row.id} · {row.part} · {pieces(row.quantity)} · {row.author_name}</option>)}
      </select></Field>}
      {kind==='install'&&extra.lifts.length>1&&<Field label="Лифт"><select required value={target} onChange={e=>setTarget(e.target.value)}>
        <option value="">Выберите лифт</option>{extra.lifts.map(lift=><option key={lift.id} value={lift.id}>{lift.label}</option>)}
      </select></Field>}
      {!reservation&&<Field label={kind==='count'?'Посчитали, шт.':'Количество, шт.'}><input type="number" inputMode="numeric" min={kind==='count'?0:1} max={max} step="1" required value={quantity} onChange={e=>setQuantity(e.target.value)}/></Field>}
      {!['claim','release'].includes(kind)&&<Field label={kind==='count'?'Причина или основание пересчёта':'Комментарий'}><textarea maxLength={300} rows={2} required={kind==='count'} value={note} onChange={e=>setNote(e.target.value)}/></Field>}
      {error&&<p className="error" role="alert">{error}</p>}
      <button className="primary" type="submit" disabled={busy}>{busy?'Сохраняем…':labels[kind]}</button>
    </form>
  </Dialog>;
}

function ItemEditor({item,request,onClose,onDone}) {
  const [error,setError]=useState(''),[busy,setBusy]=useState(false);
  const active=useRef(false);
  const fields=[['name','Название',180],['article','Артикул или код',80],['compatibility','Совместимость',180],['location','Полка или коробка',100]];
  const save=async event=>{
    event.preventDefault();
    if(active.current)return;
    active.current=true;
    setBusy(true);
    setError('');
    const body=Object.fromEntries(new FormData(event.currentTarget));
    body.minimum=Number(body.minimum);
    try{
      onDone(await request(item?path(item.code):'warehouse/',{method:item?'PATCH':'POST',body}));
    }catch(problem){setError(problem.message);}
    finally{active.current=false;setBusy(false);}
  };
  return <Dialog title={item?'Изменить карточку':'Новая запчасть'} onClose={onClose} beforeClose={()=>!active.current}>
    <form className="warehouse-form" onSubmit={save}>
      {fields.map(([name,label,maxLength],i)=><Field key={name} label={label}><input name={name} defaultValue={item?.[name]||''} required={i<2} maxLength={maxLength}/></Field>)}
      <Field label="Минимальный свободный остаток"><input name="minimum" type="number" min="0" max="999999999" defaultValue={item?.minimum??0} required/></Field>
      {error&&<p className="error" role="alert">{error}</p>}
      <button type="submit" className="primary" disabled={busy}>Сохранить</button>
    </form>
  </Dialog>;
}

const labelSizeKey='liftcontrol-warehouse-label-size';
const validMillimetres=(value,min,max)=>{
  const mm=Number(value);
  return Number.isFinite(mm)&&mm>=min&&mm<=max&&Number.isInteger(mm*10);
};

function savedLabelSize(){
  try{
    const size=JSON.parse(localStorage.getItem(labelSizeKey));
    if(validMillimetres(size?.width,20,82)&&validMillimetres(size?.height,20,300))return size;
  }catch{}
  return null;
}

function rememberLabelSize(width,height){
  try{localStorage.setItem(labelSizeKey,JSON.stringify({width,height}));}catch{}
}

const labelPrintDocument=`<!doctype html>
<html lang="ru">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>QR-наклейка</title>
  <style>
    @page { size: A4 portrait; margin: 0 }
    html, body { margin: 0; min-height: 0; background: white }
    body { padding: 8mm }
    img { display: block; width: 60mm; height: auto; break-inside: avoid }
  </style>
</head>
<body><img alt="QR-наклейка"></body>
</html>`;

function LabelPrint({url,onError}) {
  const frame=useRef(null);
  const [ready,setReady]=useState(false);
  const prepare=async()=>{
    const paper=frame.current?.contentDocument;
    const image=paper?.images[0];
    if(!image)return;
    try{
      image.src=url;
      await image.decode();
      if(frame.current?.contentDocument===paper)setReady(true);
    }catch{
      if(frame.current?.contentDocument!==paper)return;
      record('warehouse_label','print','prepare_failed');
      onError('Не удалось подготовить этикетку к печати. Можно скачать PNG.');
    }
  };
  const print=()=>{
    onError('');
    try{
      const paper=frame.current.contentWindow;
      paper.focus();
      record('warehouse_label','print','requested');
      paper.print();
    }catch{
      record('warehouse_label','print','unavailable');
      onError('Системное окно печати недоступно. Можно скачать PNG.');
    }
  };
  return <>
    <iframe ref={frame} className="warehouse-print-frame" title="Этикетка для печати"
      tabIndex={-1} aria-hidden="true" srcDoc={labelPrintDocument} onLoad={prepare}/>
    <button type="button" className="primary" disabled={!ready} onClick={print}><Printer size={17}/>Печать</button>
  </>;
}

const printerKey='liftcontrol-warehouse-label-printer';
const gapKey='liftcontrol-warehouse-label-gap';
const savedSetting=key=>{
  try{return localStorage.getItem(key);}catch{return null;}
};
const saveSetting=(key,value)=>{
  try{localStorage.setItem(key,value);}catch{}
};

function useLabelPdf(file,width,height,copies){
  const [pdf,setPdf]=useState(null);
  useEffect(()=>{
    setPdf(null);
    if(!file)return;
    let active=true, url;
    async function prepare(){
      try{
        const {makeThermalPdf}=await import('./warehouseThermalPdf');
        if(!active)return;
        const document=await makeThermalPdf(file,{width,height,copies});
        if(!active)return;
        url=URL.createObjectURL(document);
        setPdf({file,width,height,copies,url});
      }catch{
        if(!active)return;
        record('warehouse_label','thermal_pdf','prepare_failed');
        setPdf({file,width,height,copies,failed:true});
      }
    }
    prepare();
    return ()=>{
      active=false;
      if(url)URL.revokeObjectURL(url);
    };
  },[file,width,height,copies]);
  return file&&pdf?.file===file&&pdf.width===width&&pdf.height===height&&pdf.copies===copies?pdf:null;
}

function LabelDialog({item,organization,onClose}) {
  const isWindows=/Windows/i.test(navigator.userAgent);
  const [saved]=useState(savedLabelSize);
  const [format,setFormat]=useState('thermal'),[more,setMore]=useState(false);
  const [width,setWidth]=useState(saved?.width??58),[height,setHeight]=useState(saved?.height??40);
  const [gap,setGap]=useState(()=>savedSetting(gapKey)??'2'),[copies,setCopies]=useState(1);
  const [printer,setPrinter]=useState(()=>isWindows?savedSetting(printerKey)??'':'');
  const [queues,setQueues]=useState(()=>printer?[printer]:[]);
  const [busy,setBusy]=useState(''),[printerHelp,setPrinterHelp]=useState(false);
  const [status,setStatus]=useState(''),[error,setError]=useState('');
  const pending=useRef(false);
  const options=useRef(null);
  const direct=format==='thermal'&&isWindows;
  const thermalSize=validMillimetres(width,20,82)&&validMillimetres(height,20,300);
  const validCopies=Number.isInteger(Number(copies))&&Number(copies)>=1&&Number(copies)<=100;
  const validGap=gap!==''&&validMillimetres(gap,0,10);
  const printWidth=format==='thermal'&&thermalSize?Number(width):null;
  const printHeight=format==='thermal'&&thermalSize?Number(height):null;
  const [image,setImage]=useState(null);
  const label=image?.item===item&&image.organization===organization&&image.format===format&&
    image.width===printWidth&&image.height===printHeight?image:null;
  useEffect(()=>{
    setImage(null);
    if(format==='thermal'&&printWidth===null)return;
    let active=true,url;
    import('./warehouseLabels').then(async module=>{
      const file=format==='thermal'?await module.makeThermalLabel(item,organization,printWidth,printHeight)
        :await module.makeLabel(item,organization);
      if(!active)return;
      url=URL.createObjectURL(file);
      setImage({file,url,item,organization,format,width:printWidth,height:printHeight});
    }).catch(()=>{
      if(!active)return;
      record('warehouse_label','preview','prepare_failed');
      setError('Не удалось подготовить этикетку.');
    });
    return ()=>{
      active=false;
      if(url)URL.revokeObjectURL(url);
    };
  },[item,organization,format,printWidth,printHeight]);
  useEffect(()=>{
    if(more)options.current?.scrollIntoView({block:'nearest'});
  },[more]);
  const pdfFile=format==='thermal'&&validCopies&&(more||!direct)?label?.file:null;
  const pdf=useLabelPdf(pdfFile,printWidth,printHeight,Number(copies));

  const runPrinter=async action=>{
    if(pending.current||action==='print'&&(!label||!thermalSize||!validCopies||!validGap))return;
    pending.current=true;
    setBusy(action);
    setError('');
    setStatus('');
    setPrinterHelp(false);
    try{
      const {findXprinters,printOnXprinter}=await import('./warehouseXprinter');
      if(action==='find'){
        const found=await findXprinters();
        const selected=found.includes(printer)?printer:found[0]??'';
        setQueues(found);
        setPrinter(selected);
        saveSetting(printerKey,selected);
        if(!found.length){
          setPrinterHelp(true);
          setError('QZ Tray подключён, но очередь Xprinter не найдена. Проверьте её название в Windows.');
        }
        record('warehouse_label','xprinter',found.length?'found':'missing');
      }else{
        await printOnXprinter(printer,label.file,{width:printWidth,height:printHeight,copies:Number(copies),gap:Number(gap)});
        rememberLabelSize(printWidth,printHeight);
        saveSetting(gapKey,gap);
        saveSetting(printerKey,printer);
        setStatus('Задание отправлено в очередь Xprinter.');
        record('warehouse_label','xprinter','queued');
      }
    }catch{
      if(action==='find'){
        setPrinterHelp(true);
        setError('Запустите QZ Tray и разрешите подключение LiftControl.');
      }else{
        setPrinterHelp(true);
        setError('QZ Tray не подтвердил отправку. Проверьте очередь Xprinter перед повтором.');
      }
      record('warehouse_label','xprinter',action==='find'?'connection_failed':'print_unconfirmed');
    }finally{
      pending.current=false;
      setBusy('');
    }
  };
  const saveSize=action=>{
    rememberLabelSize(printWidth,printHeight);
    record('warehouse_label','thermal_pdf',action);
  };
  const share=async()=>{
    try{await navigator.share({files:[label.file]});}
    catch(problem){if(problem.name!=='AbortError')setError('Не удалось отправить этикетку. Скачайте PNG.');}
  };
  const canShare=label&&navigator.canShare?.({files:[label.file]});
  const stepCopies=step=>setCopies(Math.min(100,Math.max(1,(Number(copies)||1)+step)));
  const pdfName=pdf?.url?`${label.file.name.slice(0,-4)}-${printWidth}x${printHeight}.pdf`:'';
  const openPdf=pdf?.url?<a className="button primary" href={pdf.url} target="_blank" rel="noopener"
    onClick={()=>saveSize('open')}>Открыть PDF</a>:<button type="button" className="primary" disabled>Открыть PDF</button>;
  const primary=direct
    ?<button className="primary" type="button" disabled={!!busy||!!printer&&(!label||!validGap||!validCopies)}
      onClick={()=>runPrinter(printer?'print':'find')}>{busy?'Ожидаем QZ Tray…':printer?'Печать этикетки':'Найти принтер'}</button>
    :format==='thermal'?openPdf:label?<LabelPrint key={label.url} url={label.url} onError={setError}/>
      :<button className="primary" type="button" disabled>Печать</button>;
  const footer=<div className="warehouse-print-footer">
    <button className="button" type="button" aria-expanded={more} aria-controls={more?'warehouse-label-options':undefined}
      onClick={()=>setMore(!more)}><span aria-hidden="true">···</span> Ещё</button>
    {primary}
  </div>;
  const changeFormat=event=>{setFormat(event.target.value);setError('');setStatus('');};
  return <Dialog title="Печать этикетки" onClose={onClose} confirmChanges={false}
    className="warehouse-label-dialog" beforeClose={()=>!pending.current} footer={footer}>
    <div className="warehouse-form">
      <div className="warehouse-print-preview">
        {label?<img src={label.url} alt={'QR-наклейка · '+item.name}/>
          :<p role="status">{format==='thermal'&&!thermalSize?'Укажите размер этикетки в меню «Ещё».':error||'Готовим этикетку…'}</p>}
        {format==='thermal'&&thermalSize&&<small>{printWidth} × {printHeight} мм</small>}
        {format==='a4'&&<small>Лист A4</small>}
      </div>
      {format==='thermal'&&<div className={direct?'warehouse-print-controls':'warehouse-print-controls single'}>
        {direct&&<Field label="Принтер"><select value={printer} disabled={!!busy||!queues.length}
          onChange={event=>{setPrinter(event.target.value);saveSetting(printerKey,event.target.value);}}>
          {!queues.length&&<option value="">Не выбран</option>}
          {queues.map(name=><option key={name}>{name}</option>)}
        </select></Field>}
        <div className="warehouse-copies">
          <label htmlFor="warehouse-print-copies">Копий</label>
          <div className="warehouse-copy-stepper">
            <button type="button" aria-label="Уменьшить количество копий" disabled={!!busy||Number(copies)<=1}
              onClick={()=>stepCopies(-1)}>−</button>
            <input id="warehouse-print-copies" type="number" min="1" max="100" step="1" value={copies}
              disabled={!!busy} onChange={event=>setCopies(event.target.value)}/>
            <button type="button" aria-label="Увеличить количество копий" disabled={!!busy||Number(copies)>=100}
              onClick={()=>stepCopies(1)}>+</button>
          </div>
        </div>
      </div>}
      {status&&<small role="status">{status}</small>}
      {error&&(label||printerHelp)&&<p className="error" role="alert">{error}</p>}
      {direct&&printerHelp&&<div className="warehouse-actions">
        <a href="https://qz.io/download/?os=windows" target="_blank" rel="noopener noreferrer">QZ Tray для Windows</a>
        <a href="ms-settings:printers">Параметры принтеров Windows</a>
        <button type="button" disabled={!!busy} onClick={()=>runPrinter('find')}>Найти заново</button>
      </div>}
      {more&&<div className="warehouse-label-options" id="warehouse-label-options" ref={options}>
        <Field label="Формат печати"><select value={format} disabled={!!busy} onChange={changeFormat}>
          <option value="thermal">Термоэтикетка</option>
          <option value="a4">Лист A4</option>
        </select></Field>
        {format==='thermal'&&<div className="warehouse-label-settings">
          <Field label="Ширина, мм"><input type="number" min="20" max="82" step="0.1" value={width}
            disabled={!!busy} onChange={event=>setWidth(event.target.value)}/></Field>
          <Field label="Высота, мм"><input type="number" min="20" max="300" step="0.1" value={height}
            disabled={!!busy} onChange={event=>setHeight(event.target.value)}/></Field>
          {direct&&<Field label="Зазор, мм"><input type="number" min="0" max="10" step="0.1" value={gap}
            disabled={!!busy} onChange={event=>setGap(event.target.value)}/></Field>}
        </div>}
        <div className="warehouse-actions">
          {pdf?.url&&<a className="button" href={pdf.url} download={pdfName} onClick={()=>saveSize('download')}>Скачать PDF</a>}
          {direct&&pdf?.url&&<a className="button" href={pdf.url} target="_blank" rel="noopener" onClick={()=>saveSize('open')}>Открыть PDF</a>}
          {label&&<a className="button" href={label.url} download={label.file.name}>Скачать PNG</a>}
          {canShare&&<button type="button" onClick={share}>Поделиться PNG</button>}
          {direct&&<button type="button" disabled={!!busy} onClick={()=>runPrinter('find')}>Настроить принтер</button>}
        </div>
        {pdf?.failed&&<p className="error" role="alert">Не удалось создать PDF. Можно скачать PNG.</p>}
      </div>}
    </div>
  </Dialog>;
}

function DeleteStockCard({item,request,onClose,onDeleted}) {
  const [busy,setBusy]=useState(false),[error,setError]=useState('');
  const active=useRef(false);
  const remove=async()=>{
    if(active.current)return;
    active.current=true;
    setBusy(true);
    setError('');
    try{
      await request(path(item.code),{method:'DELETE'});
      onDeleted(item.id);
    }catch(problem){setError(problem.message);}
    finally{active.current=false;setBusy(false);}
  };
  return <Dialog title="Удалить карточку" onClose={onClose} beforeClose={()=>!active.current} confirmChanges={false}>
    <div className="warehouse-form">
      <div className="warehouse-context"><b>{item.name}</b><small>{item.article}</small></div>
      <p>Позиция исчезнет из каталога, её QR перестанет открывать карточку. Журнал движений сохранится.</p>
      {error&&<p className="error" role="alert">{error}</p>}
      <div className="warehouse-actions">
        <button type="button" disabled={busy} onClick={onClose}>Отмена</button>
        <button type="button" className="danger" disabled={busy} onClick={remove}>Удалить карточку</button>
      </div>
    </div>
  </Dialog>;
}

function ShareStockItem({item,organization,onChat,onClose}) {
  const [external,setExternal]=useState(false),[status,setStatus]=useState('');
  const [manualCopy,setManualCopy]=useState(false);
  const text=[item.name,item.article&&'Артикул: '+item.article].filter(Boolean).join('\n');
  const copy=async()=>{
    setStatus('');
    try{
      await navigator.clipboard.writeText(text);
      setStatus('Текст скопирован.');
      record('warehouse_share','warehouse','copied');
    }catch{
      setExternal(true);
      setManualCopy(true);
      setStatus('Выделите текст и скопируйте вручную.');
      record('warehouse_share','warehouse','clipboard_unavailable');
    }
  };
  const share=async()=>{
    setStatus('');
    try{
      await navigator.share({text});
      record('warehouse_share','warehouse','handed_off');
    }catch(error){
      if(error.name==='AbortError')return;
      setStatus('Системное меню не открылось. Скопируйте текст.');
      record('warehouse_share','warehouse','share_unavailable');
    }
  };
  return <Dialog title={external?'В другое приложение':'Поделиться позицией'} onClose={onClose} confirmChanges={false} className="warehouse-share-overlay">
    <div className="warehouse-form warehouse-share">
      {external?
        <label className="warehouse-share-preview">Текст сообщения
          <textarea readOnly value={text} rows={3} onFocus={event=>{if(manualCopy)event.currentTarget.select();}}/>
        </label>:
        <div className="warehouse-context"><b>{item.name}</b><small>{item.article}</small></div>}
      {!external&&onChat&&<button type="button" className="warehouse-share-choice" onClick={onChat}>
        <MessageSquare size={19}/><span><b>В чат организации</b><small>{organization} · общий чат</small></span><ChevronRight size={17}/>
      </button>}
      {!external&&<button type="button" className="warehouse-share-choice" onClick={()=>{setStatus('');setExternal(true);}}>
        <Share2 size={19}/><span><b>В другое приложение</b><small>MAX, WhatsApp и другие</small></span><ChevronRight size={17}/>
      </button>}
      {external&&typeof navigator.share==='function'&&<button type="button" className="primary" onClick={share}><Share2 size={18}/>Выбрать приложение</button>}
      <button type="button" onClick={copy}><Copy size={18}/>{external?'Скопировать текст':'Скопировать описание'}</button>
      {status&&<p className="notice" role="status">{status}</p>}
    </div>
  </Dialog>;
}

function StockCard({item,access,people,requests,user,request,onClose,onChanged,onQrCreated,onDeleted,onShareToChat}) {
  const [operation,setOperation]=useState(null),[edit,setEdit]=useState(false),[label,setLabel]=useState(false);
  const [uploading,setUploading]=useState(false),[error,setError]=useState('');
  const [confirmDelete,setConfirmDelete]=useState(false),[creatingQr,setCreatingQr]=useState(false);
  const [sharing,setSharing]=useState(false);
  const qrPending=useRef(false);
  const canDelete=item.on_hand===0&&item.held===0&&item.reserved===0;
  const openLabel=async()=>{
    if(item.qr_created){setLabel(true);return;}
    if(qrPending.current)return;
    qrPending.current=true;
    setCreatingQr(true);
    setError('');
    try{
      const data=await request(path(item.code)+'qr/',{method:'POST'});
      onQrCreated(data);
      setLabel(true);
    }catch(problem){setError(problem.message);}
    finally{qrPending.current=false;setCreatingQr(false);}
  };
  const move=(kind,extra)=>setOperation({kind,extra});
  const reserves=access.reservations.filter(row=>row.item===item.id);
  const upload=async event=>{
    const file=event.target.files?.[0];
    event.target.value='';
    if(!file||uploading)return;
    if(file.size>10*1024*1024){setError('Выберите фото до 10 МБ.');return;}
    setError('');
    setUploading(true);
    try{
      const body=new FormData();
      body.append('file',file);
      onChanged(await request(path(item.code)+'photo/',{method:'POST',body}));
    }catch(problem){setError(problem.message);}
    finally{setUploading(false);}
  };
  return <>
    <Dialog title="Карточка запчасти" onClose={onClose} beforeClose={()=>!uploading&&!qrPending.current} confirmChanges={false}>
      <div className="warehouse-form">
        <div className="warehouse-context">{item.photo&&<img className="warehouse-part-photo" src={item.photo} alt={item.name}/>}
          <h3>{item.name}</h3><span>{item.article}</span>
          {item.compatibility&&<small>{item.compatibility}</small>}{item.location&&<small>Место хранения · {item.location}</small>}
        </div>
        <dl className="warehouse-balances">
          <div><dt>На складе</dt><dd>{pieces(item.on_hand)}</dd></div><div><dt>В резерве</dt><dd>{pieces(item.reserved)}</dd></div>
          <div><dt>Можно выдать</dt><dd>{pieces(item.available)}</dd></div>{access.can_self_issue&&<div><dt>У меня</dt><dd>{pieces(item.mine)}</dd></div>}
        </dl>
        <button type="button" className="warehouse-share-action" onClick={()=>setSharing(true)}><Share2 size={18}/>Поделиться</button>
        {access.can_self_issue&&<div className="warehouse-actions">
          <button type="button" className="primary" disabled={!item.available} onClick={()=>move('take')}>Взять</button>
          <button type="button" disabled={!item.mine} onClick={()=>move('return')}>Вернуть</button>
          <button type="button" disabled={!item.mine||!access.transfer_targets?.length} onClick={()=>move('transfer')}>Передать</button>
        </div>}
        {reserves.map(row=><div key={row.request} className="warehouse-row-note">
          <span><b>Резерв · {pieces(row.quantity)}</b><small>Запрос № {row.request} · {row.technician}</small></span>
          {access.can_manage&&<button type="button" onClick={()=>move('claim',row)}>Выдать резерв</button>}
          {access.can_manage&&<button type="button" onClick={()=>move('release',row)}>Снять</button>}
        </div>)}
        {!access.can_manage&&access.can_receive&&<div className="warehouse-actions"><button type="button" onClick={()=>move('receive')}><Plus size={17}/>Приход</button></div>}
        {access.can_manage&&<>
          {!!item.holders?.length&&<details><summary>У механиков · {pieces(item.held)}</summary><ul>{item.holders.map(row=><li key={row.id}>{row.name} · {pieces(row.quantity)}</li>)}</ul></details>}
          <div className="warehouse-actions">
            <button type="button" onClick={()=>move('receive')}><Plus size={17}/>Приход</button>
            <button type="button" disabled={!item.available||!people.length} onClick={()=>move('issue')}>Выдать</button>
            <button type="button" disabled={!item.available||!requests.length} onClick={()=>move('reserve')}>Резерв</button>
            <button type="button" onClick={()=>move('count')}>Сверить остаток</button>
            <button type="button" onClick={()=>setEdit(true)}>Изменить карточку</button>
          </div>
          <div className="warehouse-actions">
            <button type="button" disabled={creatingQr} onClick={openLabel}><ScanLine size={17}/>{item.qr_created?'Посмотреть QR':creatingQr?'Создаём QR…':'Создать QR'}</button>
            <label className="warehouse-photo"><ImagePlus size={17}/>{uploading?'Загружаем…':item.photo?'Заменить фото':'Добавить фото'}
              <input aria-label="Фото запчасти" type="file" accept="image/jpeg,image/png,image/webp" disabled={uploading} onChange={upload}/>
            </label>
          </div>
          <div className="warehouse-actions">
            <button type="button" className="danger" disabled={!canDelete||uploading||creatingQr} onClick={()=>setConfirmDelete(true)}><Trash2 size={17}/>Удалить карточку</button>
            {!canDelete&&<small>Удаление доступно при нулевом остатке на складе, у механиков и в резерве.</small>}
          </div>
        </>}
        {error&&<p className="error" role="alert">{error}</p>}
      </div>
    </Dialog>
    {sharing&&<ShareStockItem item={item} organization={user.organization} onClose={()=>setSharing(false)}
      onChat={onShareToChat?()=>{record('warehouse_share','warehouse','chat_draft');onShareToChat(item);}:null}/>}
    {operation&&<Operation {...operation} {...{item,requests,request}} people={operation.kind==='transfer'?access.transfer_targets:people} onClose={()=>setOperation(null)} onDone={row=>{setOperation(null);onChanged(row);}}/>}
    {edit&&<ItemEditor {...{item,request}} onClose={()=>setEdit(false)} onDone={row=>{setEdit(false);onChanged(row);}}/>}
    {label&&<LabelDialog item={item} organization={user.organization} onClose={()=>setLabel(false)}/>}
    {confirmDelete&&<DeleteStockCard {...{item,request,onDeleted}} onClose={()=>setConfirmDelete(false)}/>}
  </>;
}

export function WarehouseHistory({user,ticket,elevator}) {
  const request=useStockApi(user.organization_id);
  const [rows,setRows]=useState(null),[before,setBefore]=useState(null),[next,setNext]=useState(null),[error,setError]=useState('');
  useEffect(()=>{
    const abort=new AbortController(), params=new URLSearchParams();
    if(ticket)params.set('ticket',ticket);
    if(elevator)params.set('elevator',elevator);
    if(before)params.set('before',before);
    setError('');
    request('warehouse/movements/?'+params,{signal:abort.signal}).then(result=>{
      if(abort.signal.aborted)return;
      setRows(old=>before?[...(old||[]),...result.results]:result.results);
      setNext(result.next);
    }).catch(problem=>{if(!abort.signal.aborted){setError(problem.message);setNext(null);}});
    return ()=>abort.abort();
  },[request,ticket,elevator,before]);
  return <div className="warehouse-form">
    {rows?.map(row=><article key={row.id} className="warehouse-row-note">
      <span><b>{ticket||elevator?row.name:row.label+' · '+row.name}</b><small>{[row.article,row.lift,row.ticket&&'Заявка № '+row.ticket,row.request&&'Запрос № '+row.request].filter(Boolean).join(' · ')}</small>{row.note&&<small>{row.note}</small>}</span>
      <span><b>{pieces(row.quantity)}</b><small>{row.source_technician?row.source_technician+' → '+row.technician:row.actor+(row.technician&&row.technician!==row.actor?' · '+row.technician:'')}</small><small>{new Date(row.created_at).toLocaleString('ru-RU',{timeZone:user.timezone,dateStyle:'short',timeStyle:'short'})}</small></span>
    </article>)}
    {rows?.length===0&&!error&&<p className="empty">Движений пока нет.</p>}
    {rows===null&&!error&&<p role="status">Загружаем движения…</p>}
    {error&&<p className="error" role="alert">{error}</p>}
    {next&&<button type="button" onClick={()=>{setNext(null);setBefore(next);}}>Показать ещё</button>}
  </div>;
}

export function TicketStock({user,ticket}) {
  const request=useStockApi(user.organization_id);
  const [rows,setRows]=useState(null),[picked,setPicked]=useState(null),[error,setError]=useState('');
  const [open,setOpen]=useState(false),[version,setVersion]=useState(0);
  const lifts=[[ticket.elevator,ticket.elevator_label],[ticket.second_elevator,ticket.second_elevator_label],
    ...(ticket.extra_elevators||[]).map((id,i)=>[id,ticket.extra_elevator_labels?.[i]])]
    .filter(([id])=>id).map(([id,label])=>({id,label:label||'Лифт № '+id}));
  const load=async()=>{
    setOpen(true);setRows(null);setError('');
    try{setRows((await request('warehouse/')).items.filter(row=>row.mine>0));}
    catch(problem){setError(problem.message);}
  };
  return <section className="ticket-detail-section">
    <header className="ticket-section-heading"><h2>Запчасти</h2>
      {user.role==='MECHANIC'&&ticket.can_complete&&ticket.priority!=='ENTRAPMENT'&&lifts.length>0&&<button type="button" onClick={load}><Package size={17}/>Установить запчасть</button>}
    </header>
    {version>0&&<p className="notice" role="status">Установка сохранена в истории лифта.</p>}
    <WarehouseHistory key={version} user={user} ticket={ticket.id}/>
    {open&&<Dialog title="Запчасти у меня" onClose={()=>setOpen(false)} confirmChanges={false}>
      {error&&<p className="error" role="alert">{error}</p>}{!rows&&!error&&<p role="status">Загружаем остатки…</p>}
      {rows?.length===0&&<p className="empty">У вас нет запчастей на руках. Получите их в разделе «Склад».</p>}
      {rows?.map(row=><button type="button" className="list-row" key={row.id} onClick={()=>setPicked(row)}><span><b>{row.name}</b><small>{row.article} · {pieces(row.mine)}</small></span><ChevronRight size={17}/></button>)}
    </Dialog>}
    {picked&&<Operation kind="install" item={picked} extra={{ticket:ticket.id,elevator:lifts.length===1?lifts[0].id:'',liftLabel:lifts.length===1?lifts[0].label:ticket.address,lifts}} request={request}
      onClose={()=>setPicked(null)} onDone={()=>{setPicked(null);setOpen(false);setVersion(old=>old+1);}}/>}
  </section>;
}

export default function Warehouse({user,data,requests,onRequestsChanged,initialCode,onInitialOpen,onShareToChat}) {
  const request=useStockApi(user.organization_id);
  const [catalog,setCatalog]=useState(null),[item,setItem]=useState(null),[tab,setTab]=useState('stock');
  const [scan,setScan]=useState(false),[create,setCreate]=useState(false),[search,setSearch]=useState('');
  const [error,setError]=useState(''),[busy,setBusy]=useState(false),[notice,setNotice]=useState('');
  const catalogSequence=useRef(0), itemSequence=useRef(0);
  const load=useCallback(async signal=>{
    const serial=++catalogSequence.current;
    try{
      const rows=await request('warehouse/',{signal});
      if(!signal?.aborted&&serial===catalogSequence.current)setCatalog(rows);
    }catch(problem){if(!signal?.aborted&&serial===catalogSequence.current)setError(problem.message);}
  },[request]);
  useEffect(()=>{
    const abort=new AbortController();
    load(abort.signal);
    return ()=>abort.abort();
  },[load]);
  useEffect(()=>{
    if(tab==='requests'){
      const abort=new AbortController();
      load(abort.signal);
      return ()=>abort.abort();
    }
  },[tab,data.parts,load]);
  const open=useCallback(async (code,scanned=false,signal)=>{
    const sequence=++itemSequence.current;
    setScan(false);setError('');setBusy(true);
    try{
      const row=await request(path(code),{signal});
      if(signal?.aborted)return;
      if(scanned&&row.qr_created===false)throw Error('Для этой запчасти QR ещё не создан.');
      if(sequence===itemSequence.current)setItem(row);
    }catch(problem){
      if(signal?.aborted)return;
      record('warehouse_item','lookup',problem.status||'network');
      if(sequence===itemSequence.current)setError(problem.status===404?'Запчасть отсутствует в выбранной организации. Проверьте наклейку и организацию.':problem.message);
    }finally{if(!signal?.aborted&&sequence===itemSequence.current)setBusy(false);}
  },[request]);
  useEffect(()=>{
    if(!initialCode)return;
    const abort=new AbortController();
    open(initialCode,false,abort.signal).then(()=>{if(!abort.signal.aborted)onInitialOpen();});
    return ()=>abort.abort();
  },[initialCode,onInitialOpen,open]);
  const changed=async row=>{
    setItem(current=>current?.code===row.code?{...current,...row}:current);
    setNotice('Сохранено.');
    await Promise.all([open(row.code),load(),onRequestsChanged?.()]);
  };
  const deleted=id=>{
    ++itemSequence.current;
    setItem(null);
    setBusy(false);
    setCatalog(current=>current&&({...current,items:current.items.filter(row=>row.id!==id)}));
    setNotice('Карточка удалена.');
    load();
  };
  const stock=catalog||empty;
  const labelsForTabs=[['stock','Остатки'],...(stock.can_self_issue?[['mine','У меня']]:[]),['requests','Запросы'],['moves','Движения'],...(stock.can_manage?[['count','Инвентаризация']]:[])];
  const terms=search.toLocaleLowerCase('ru').trim().split(/\s+/).filter(Boolean);
  const rows=stock.items.filter(row=>{
    const haystack=[row.name,row.article,row.compatibility,row.location].join(' ').toLocaleLowerCase('ru');
    return (tab!=='mine'||row.mine>0)&&terms.every(term=>haystack.includes(term));
  });
  const reserves=new Set(stock.reservations.map(row=>row.request));
  return <section className="warehouse">
    <header className="page-heading warehouse-heading"><h1>Склад</h1><div className="warehouse-actions">
      <button type="button" className="primary" disabled={busy} onClick={()=>setScan(true)}><ScanLine size={20}/>Сканировать QR</button>
      {stock.can_manage&&<button type="button" onClick={()=>setCreate(true)}><Plus size={18}/>Запчасть</button>}
    </div></header>
    <nav className="warehouse-tabs" aria-label="Разделы склада">{labelsForTabs.map(([id,label])=><button key={id} type="button" aria-current={tab===id?'page':undefined} onClick={()=>{setTab(id);setSearch('');setNotice('');}}>{label}</button>)}</nav>
    {notice&&<p className="notice" role="status">{notice}</p>}
    {error&&<p className="error" role="alert">{error} <button type="button" onClick={()=>{setError('');load();}}>Обновить</button></p>}
    {busy&&<p className="notice" role="status">Открываем карточку…</p>}
    {!catalog&&!error&&<p role="status">Загружаем склад…</p>}
    {catalog&&['stock','mine','count'].includes(tab)&&<>
      {tab==='stock'&&user.role!=='MECHANIC'&&<div className="warehouse-summary">
        <div><small>На складе</small><b>{format.format(stock.items.filter(row=>row.on_hand>0).length)} поз.</b></div>
        <div><small>У механиков</small><b>{pieces(stock.items.reduce((total,row)=>total+row.held,0))}</b></div>
        <div><small>Требуют пополнения</small><b>{format.format(stock.items.filter(row=>row.available<=row.minimum).length)} поз.</b></div>
      </div>}
      {tab==='count'&&<p className="notice">Откройте позицию и выберите «Сверить остаток».</p>}
      <div className="warehouse-inline"><label className="warehouse-search"><Search size={18}/><input aria-label="Поиск по складу" type="search" placeholder="Название, артикул или полка" value={search} onChange={e=>setSearch(e.target.value)}/></label><button type="button" onClick={()=>load()}>Обновить</button></div>
      <div className="warehouse-form">
        {!rows.length&&<p className="empty">Запчасти не найдены.</p>}
        {rows.map(row=><button type="button" key={row.id} className="warehouse-row" onClick={()=>open(row.code)}>
          <span className="warehouse-icon" aria-hidden="true"><Package size={20}/>
            {row.photo&&<img key={row.photo} src={row.photo} alt="" loading="lazy" decoding="async" onError={event=>{event.currentTarget.hidden=true;}}/>}
          </span>
          <span className="warehouse-part"><b>{row.name}</b><small>{[row.article,row.compatibility,row.location].filter(Boolean).join(' · ')}</small></span>
          <span className="warehouse-quantities">{tab==='mine'?<span><b>{row.mine}</b><small>У меня</small></span>:<>
            <span><b>{row.on_hand}</b><small>На складе</small></span><span><b>{row.reserved}</b><small>В резерве</small></span>
            <span><b>{row.held}</b><small>У механиков</small></span><span className={row.available<=row.minimum?'warehouse-low':''}><b>{row.available}</b><small>Можно выдать</small></span>
          </>}</span><ChevronRight size={18} className="warehouse-arrow"/>
        </button>)}
      </div>
    </>}
    {tab==='requests'&&<>{stock.reservations.map(row=><div className="warehouse-row-note" key={row.request}>
      <span><b>{row.name} · {pieces(row.quantity)}</b><small>Запрос № {row.request} · {row.technician} · В резерве</small></span>
      <button type="button" onClick={()=>{const match=stock.items.find(entry=>entry.id===row.item);if(match)open(match.code);}}>Открыть карточку</button>
    </div>)}{requests}</>}
    {tab==='moves'&&<WarehouseHistory user={user}/>}
    {scan&&<Suspense fallback={<p role="status">Открываем сканер…</p>}><Scanner onCode={code=>open(code,true)} onClose={()=>setScan(false)}/></Suspense>}
    {create&&<ItemEditor request={request} onClose={()=>setCreate(false)} onDone={row=>{setCreate(false);changed(row);}}/>}
    {item&&<StockCard item={item} access={stock} people={data.technicians.filter(row=>row.active&&row.role==='MECHANIC')}
      requests={data.parts.filter(row=>!['ISSUED','CANCELED'].includes(row.status)&&!reserves.has(row.id))}
      {...{user,request,onShareToChat}} onChanged={changed} onDeleted={deleted}
      onQrCreated={row=>setItem(current=>current?.id===row.id?{...current,...row}:current)} onClose={()=>{++itemSequence.current;setBusy(false);setItem(null);}}/>}
  </section>;
}
