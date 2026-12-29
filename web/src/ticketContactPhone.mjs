// No dialing from the notification or an untrusted URL. A user can choose
// the current contact only in the authenticated ticket card.
export function ticketContactPhone(value){
 if(typeof value!=="string")return null;
 const raw=value.replace(/^ +| +$/g,"");if(!/^\+?[0-9 ()-]+$/.test(raw))return null;
 const phone=raw.replace(/[ ()-]/g,"");
 return /^\+?[0-9]{7,15}$/.test(phone)?phone:null;
}
