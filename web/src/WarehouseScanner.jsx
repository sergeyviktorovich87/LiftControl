import React,{useEffect,useRef,useState} from 'react';
import {Camera,ImagePlus,ScanLine} from 'lucide-react';
import jsQR from 'jsqr';
import {Dialog,Field} from './components';
import {record} from './api';

const codePattern = /^(?:LCW1:)?([a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12})$/i;

function decode(canvas,source,width,height) {
  const scale=Math.min(1,960/Math.max(width,height));
  canvas.width=Math.max(1,Math.round(width*scale));
  canvas.height=Math.max(1,Math.round(height*scale));
  const context=canvas.getContext('2d',{willReadFrequently:true});
  context.drawImage(source,0,0,canvas.width,canvas.height);
  const {data}=context.getImageData(0,0,canvas.width,canvas.height);
  return jsQR(data,canvas.width,canvas.height,{inversionAttempts:'dontInvert'})?.data;
}

export default function WarehouseScanner({onCode,onClose}) {
  const video=useRef(null), stream=useRef(null), done=useRef(false), alive=useRef(true);
  const lastInvalid=useRef(null), deliver=useRef(null);
  const [camera,setCamera]=useState(true), [manual,setManual]=useState(''), [message,setMessage]=useState('');
  deliver.current=(value,source)=>{
    if(!alive.current||done.current)return false;
    const match=codePattern.exec((value||'').trim());
    if(!match){
      if(lastInvalid.current!==value){lastInvalid.current=value;record('warehouse_scan',source,'invalid');}
      setMessage('QR-код склада не распознан. Попробуйте другую наклейку или введите код.');
      return false;
    }
    done.current=true;
    stream.current?.getTracks().forEach(track=>track.stop());
    record('warehouse_scan',source,'ok');
    onCode(match[1].toLowerCase());
    return true;
  };
  useEffect(()=>{
    alive.current=true;
    return ()=>{alive.current=false;};
  },[]);
  useEffect(()=>{
    if(!camera)return;
    const canvas=document.createElement('canvas');
    let active=true, timer, media;
    const tick=()=>{
      if(!active||done.current)return;
      const frame=video.current;
      if(frame?.readyState>=2&&frame.videoWidth&&!document.hidden){
        try{
          const value=decode(canvas,frame,frame.videoWidth,frame.videoHeight);
          if(value&&deliver.current(value,'camera'))return;
        }catch{
          record('warehouse_scan','camera','decode_error');
          setMessage('Изображение с камеры не читается. Выберите фото или введите код.');
          setCamera(false);
          return;
        }
      }
      timer=setTimeout(tick,160);
    };
    (async()=>{
      try{
        media=await navigator.mediaDevices.getUserMedia({video:{facingMode:{ideal:'environment'}},audio:false});
        if(!active||done.current){media.getTracks().forEach(track=>track.stop());return;}
        stream.current=media;
        video.current.srcObject=media;
        await video.current.play();
        tick();
      }catch(error){
        if(!active||done.current)return;
        record('warehouse_scan','camera',error.name||'unavailable');
        setMessage('Камера недоступна. Разрешите доступ к камере или выберите фото наклейки.');
        setCamera(false);
      }
    })();
    return ()=>{
      active=false;
      clearTimeout(timer);
      media?.getTracks().forEach(track=>track.stop());
      if(stream.current===media)stream.current=null;
    };
  },[camera]);

  const fromFile=async event=>{
    const file=event.target.files?.[0];
    event.target.value='';
    if(!file)return;
    if(file.size>20*1024*1024){setMessage('Выберите фото размером до 20 МБ.');return;}
    const url=URL.createObjectURL(file);
    try{
      const image=new Image();
      image.src=url;
      await image.decode();
      deliver.current(decode(document.createElement('canvas'),image,image.naturalWidth,image.naturalHeight),'image');
    }catch{
      if(!alive.current||done.current)return;
      record('warehouse_scan','image','decode_error');
      setMessage('Фото не открылось. Попробуйте JPEG, PNG или сделайте новое фото.');
    }finally{URL.revokeObjectURL(url);}
  };
  return <Dialog title="Сканировать QR" onClose={onClose} confirmChanges={false}>
    <div className="warehouse-form">
      {camera?<div className="warehouse-video"><video ref={video} playsInline muted autoPlay aria-label="Изображение с камеры"/><ScanLine aria-hidden="true"/></div>
        :<button type="button" onClick={()=>{setMessage('');setCamera(true);}}><Camera size={18}/>Открыть камеру</button>}
      <p>Наведите камеру на QR-код на коробке или пакете.</p>
      {message&&<p className="notice" role="status">{message}</p>}
      <label className="warehouse-photo"><ImagePlus size={18}/>Выбрать фото QR<input type="file" accept="image/*" aria-label="Выбрать фото QR" onChange={fromFile}/></label>
      <form className="warehouse-inline" onSubmit={event=>{event.preventDefault();deliver.current(manual,'manual');}}>
        <Field label="Код с наклейки"><input value={manual} maxLength={70} onChange={event=>setManual(event.target.value)} autoCapitalize="none" spellCheck={false}/></Field>
        <button type="submit" disabled={!manual.trim()}>Открыть</button>
      </form>
    </div>
  </Dialog>;
}
