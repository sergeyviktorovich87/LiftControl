import test from 'node:test';
import assert from 'node:assert/strict';
import {chooseSeasonalPeek,HOME_SEASONS,PEEK_COOLDOWN,PEEK_SIZE,PEEK_TIME} from '../src/home-seasonal.mjs';
const rect=(left,top,right,bottom)=>({left,right,top,bottom});
function mobile(width){
 return {viewport:rect(8,8,width-8,750),header:rect(0,0,width,122),duty:rect(12,65,width-12,112),
  heading:rect(12,154,width-12,207),blocked:[rect(12,159,153,202),rect(width-100,703,width-12,749)]};
}
for(const width of [320,390])test('alternates safe pockets at '+width+'px',()=>{
 const inputs=mobile(width);
 const first=chooseSeasonalPeek(inputs);
 const second=chooseSeasonalPeek({...inputs,previous:first?.id});
 assert(first&&second);
 assert.notEqual(first.id,second.id);
 assert(Math.abs(first.x-second.x)>=PEEK_SIZE);
 for(const a of [first,second]){
  assert(a.x>=157&&a.x+PEEK_SIZE<=width-12&&a.y>=154&&a.y+PEEK_SIZE<=207);
 }
});
test('refuses overlap or lack of space rather than reusing the same spot',()=>{
 const inputs={...mobile(320),header:rect(0,0,320,135)};
 const unavailable=rect(150,152,270,209);
 const first=chooseSeasonalPeek({...inputs,blocked:[...inputs.blocked,unavailable]});
 assert.equal(first,null);
 assert.equal(chooseSeasonalPeek({...inputs,heading:null}),null);
 const right=chooseSeasonalPeek({...inputs,blocked:[...inputs.blocked,rect(150,152,258,209)]});
 assert(right);
 assert.equal(chooseSeasonalPeek({...inputs,blocked:[...inputs.blocked,rect(150,152,258,209)],previous:right.id}),null);
});
test('decor enum and timing are bounded and non-interactive geometry',()=>{
 assert.deepEqual(HOME_SEASONS,['off','winter','spring','summer','autumn']);
 assert(PEEK_TIME<2000&&PEEK_COOLDOWN>=10*60*1000);
});
