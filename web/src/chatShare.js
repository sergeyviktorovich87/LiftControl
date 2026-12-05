const KEY='liftcontrol.chat-share.v1';
export const CHAT_TEXT_MAX=4000;
const TTL_MS=5*60*1000;

export function takeChatShare(storage,now=Date.now()){
 try{
  const raw=storage.getItem(KEY);
  if(raw===null)return null;
  storage.removeItem(KEY);
  const value=JSON.parse(raw);
  if(!value||typeof value.body!=='string'||!value.body.trim()||value.body.length>CHAT_TEXT_MAX||
     !Number.isFinite(value.created)||value.created>now||now-value.created>TTL_MS)return null;
  return value.body;
 }catch{return null;}
}

export function appendChatText(existing,text){
 const addition=typeof text==='string'?text.trim():'';
 if(!addition)return null;
 const combined=existing.trim()?existing+'\n\n'+addition:addition;
 if(combined.length>CHAT_TEXT_MAX)throw new RangeError('Сообщение должно быть не длиннее 4000 символов. Сократите текст и попробуйте ещё раз.');
 return combined;
}
