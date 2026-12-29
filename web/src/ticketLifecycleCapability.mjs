// A new page does not prove that the *active* worker can consume lifecycle pushes.
// Return the responder itself, not just a boolean, so callers can recheck at POST.
export function ticketLifecycleCapability(registration,{timeout=500,Channel=globalThis.MessageChannel}={}){
 const active=registration?.active;
 if(!active||typeof Channel!=="function")return Promise.resolve(null);
 return new Promise(resolve=>{
  let channel,timer;try{channel=new Channel();}catch{return resolve(null);}
  const finish=value=>{clearTimeout(timer);channel.port1.close();resolve(value);};
  timer=setTimeout(()=>finish(null),timeout);
  channel.port1.onmessage=e=>finish(e.data?.ticket_lifecycle===true&&registration.active===active?active:null);
  try{active.postMessage({type:"ticket-lifecycle-capability"},[channel.port2]);}catch{finish(null);}
 });
}
