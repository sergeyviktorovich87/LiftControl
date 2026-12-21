export function shouldRetryTicketOpen(error){
 const status=error?.status;
 return !status||status===408||status===429||status>=500;
}

export function nextReceiptPage(rows,userId,messageCursor,scannedThrough){
 const pending=rows.filter(m=>m.id<=messageCursor&&m.author===userId&&!m.read_at);
 if(!pending.length)return null;
 return (pending.find(m=>m.id>scannedThrough)??pending[0]).id-1;
}

export function mergePrivateMessages(rows, updates, receiptsOnly=false){
 const merged=new Map(rows.map(message=>[message.id,message]));
 let changed=false;
 for(const update of updates){
  const existing=merged.get(update.id);
  if(receiptsOnly){
   if(!existing||existing.read_at||!update.read_at)continue;
   merged.set(update.id,{...existing,read_at:update.read_at});
  }else if(existing){
   if(existing.read_at||!update.read_at)continue;
   merged.set(update.id,{...existing,read_at:update.read_at});
  }else merged.set(update.id,update);
  changed=true;
 }
 return changed?[...merged.values()].sort((a,b)=>a.id-b.id):rows;
}
