import React,{useRef,useState} from 'react';
import {Camera} from 'lucide-react';
import {api} from './api';
import Avatar,{profileRole} from './Avatar';

export default function ProfileAvatar({user,onChange}){
 const input=useRef(null),working=useRef(false);
 const [busy,setBusy]=useState(false),[error,setError]=useState(''),[notice,setNotice]=useState('');
 async function save(photo){
  if(working.current)return;
  working.current=true;setBusy(true);setError('');setNotice('');
  try{
   const body=photo?new FormData():undefined;
   if(photo){
    if(photo.size>5*1024*1024)throw new Error('Выберите фото размером до 5 МБ.');
    body.append('photo',photo);
   }
   const result=await api('me/avatar/',{method:photo?'POST':'DELETE',body,organization:user.organization_id});
   onChange(result.avatar_url);
   setNotice(photo?'Фото профиля сохранено.':'Фото профиля удалено.');
  }catch(e){setError(e.message);}
  finally{working.current=false;setBusy(false);}
 }
 return <div className="profile-photo-card" aria-busy={busy}>
  <Avatar className="profile-photo" name={user.name} url={user.avatar_url}/>
  <h2>{user.name}</h2><p>{profileRole(user)}</p>
  <input hidden ref={input} type="file" accept="image/jpeg,image/png,image/webp,.jpeg,.jpg,.png,.webp" onChange={event=>{
   const photo=event.target.files?.[0];event.target.value='';
   if(photo)void save(photo);
  }}/>
  <div className="profile-photo-actions">
   <button type="button" className="primary" disabled={busy} onClick={()=>input.current?.click()}><Camera size={19}/>{busy?'Сохраняем…':user.avatar_url?'Заменить фото':'Добавить фото'}</button>
   {user.avatar_url&&<button type="button" disabled={busy} onClick={()=>void save(null)}>Удалить фото</button>}
  </div>
  {notice&&<p role="status">{notice}</p>}
  {error&&<p className="error" role="alert">{error}</p>}
 </div>;
}
