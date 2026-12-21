export const HOME_SEASONS=Object.freeze(['off','winter','spring','summer','autumn']);
export const PEEK_SIZE=32, PEEK_TIME=1550, PEEK_COOLDOWN=15*60*1000;
const inside=(r,b)=>r.left>=b.left&&r.right<=b.right&&r.top>=b.top&&r.bottom<=b.bottom;
const overlaps=(r,b,p=0)=>r.left<b.right+p&&r.right>b.left-p&&r.top<b.bottom+p&&r.bottom>b.top-p;
const box=(x,y)=>({left:x,top:y,right:x+PEEK_SIZE,bottom:y+PEEK_SIZE});

export function chooseSeasonalPeek({viewport,heading,duty,header,blocked=[],previous}){
 if(!viewport||!heading||!duty||!header)return null;
 const choices=[];
 const add=(id,x,y,region)=>{
  const rect=box(Math.round(x),Math.round(y));
  if(id!==previous&&inside(rect,viewport)&&inside(rect,region)&&!blocked.some(b=>overlaps(rect,b,4)))choices.push({id,x:rect.left,y:rect.top});
 };
 const y=heading.top+(heading.bottom-heading.top-PEEK_SIZE)/2;
 add('heading-right',heading.right-PEEK_SIZE-5,y,heading);
 add('heading-middle',heading.right-2*PEEK_SIZE-14,y,heading);
 add('heading-left',heading.left+5,y,heading);
 const gap={left:heading.left,right:heading.right,top:header.bottom,bottom:heading.top};
 add('shelf-right',Math.min(duty.right,heading.right)-PEEK_SIZE-5,gap.bottom-PEEK_SIZE,gap);
 add('shelf-left',Math.max(duty.left,heading.left)+5,gap.bottom-PEEK_SIZE,gap);
 return choices[0]??null;
}
