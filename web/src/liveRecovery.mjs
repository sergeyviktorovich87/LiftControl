export function shouldRetryTicketOpen(error){
 const status=error?.status;
 return !status||status===408||status===429||status>=500;
}

export function nextReceiptPage(rows,userId,messageCursor,scannedThrough){
 const pending=rows.filter(m=>m.id<=messageCursor&&m.author===userId&&!m.read_at);
 if(!pending.length)return null;
 return (pending.find(m=>m.id>scannedThrough)??pending[0]).id-1;
}
