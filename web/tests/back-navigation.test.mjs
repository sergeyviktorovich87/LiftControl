import test from 'node:test';
import assert from 'node:assert/strict';
import {createBackNavigation} from '../src/backNavigation.js';
function setup(){
 let position=0;const entries=[{}],listeners=new Set(),win={location:{href:'https://example.test/#objects'},addEventListener:(_,fn)=>listeners.add(fn),removeEventListener:(_,fn)=>listeners.delete(fn)};
 win.history={get length(){return entries.length;},get state(){return entries[position];},pushState(state){entries.splice(++position);entries.push(state);},replaceState(state){entries[position]=state;},back(){this.go(-1);},go(delta){const next=position+delta;if(next<0||next>=entries.length)return;position=next;const event={state:entries[position],stopImmediatePropagation(){}};for(const fn of listeners)fn(event);}};
 return {nav:createBackNavigation(win),win,position:()=>position};
}
test('system back unwinds photo, folder, lift section and card one screen at a time',()=>{
 const {nav,win,position}=setup(),closed=[];
 for(const id of ['card','documents','folder','photo'])nav.register(id,()=>closed.push(id));
 for(const id of ['photo','folder','documents','card']){win.history.back();assert.equal(closed.at(-1),id);}
 assert.equal(position(),0);assert.equal(nav.hasLayers(),false);
});
test('canceling loss of unsaved changes restores history; accepting then leaves once',()=>{
 const {nav,win,position}=setup();let allow=false,closed=0;
 nav.register('form',()=>closed++,()=>allow);
 win.history.back();assert.equal(position(),1);assert.equal(closed,0);assert.equal(nav.hasLayers(),true);
 allow=true;nav.back();assert.equal(closed,1);assert.equal(position(),0);
});
test('StrictMode cleanup and remount do not duplicate history entries',async()=>{
 const {nav,position}=setup();const dispose=nav.register('card',()=>{});dispose();nav.register('card',()=>{});
 await Promise.resolve();assert.equal(position(),1);nav.back();assert.equal(position(),0);
});
test('programmatic successful close removes its entry without closing its parent',async()=>{
 const {nav,position}=setup();let closed=0;nav.register('card',()=>closed++);const dispose=nav.register('editor',()=>{});
 dispose();await Promise.resolve();assert.equal(position(),1);assert.equal(closed,0);nav.back();assert.equal(closed,1);
});
test('multi-entry back closes nested layers in reverse order',()=>{
 const {nav,win}=setup(),closed=[];
 for(const id of ['card','section','form'])nav.register(id,()=>closed.push(id));
 win.history.go(-3);assert.deepEqual(closed,['form','section','card']);
});
test('forward into a disposed transient view cannot create an invisible navigation layer',()=>{
 const {nav,win}=setup();nav.register('card',()=>{});nav.back();win.history.go(1);
 assert.deepEqual(win.history.state.lcLayers,[]);assert.equal(nav.hasLayers(),false);
});
test('switching organization or page discards old callbacks without logging content',()=>{
 const {nav,win}=setup();let closed=0;nav.register('card',()=>closed++);nav.clear();win.history.back();assert.equal(closed,0);
});
test('a route-backed form uses its existing entry and a saved form can bypass discard guard',()=>{
 const {nav,win,position}=setup();win.history.pushState({commissioning:true});
 let closed=0;nav.register('route-form',()=>closed++,()=>false,{reuseCurrent:true});
 assert.equal(position(),1);nav.back({force:true});assert.equal(position(),0);assert.equal(closed,1);
});
test('unmount after a route replacement does not navigate away from the saved result',async()=>{
 const {nav,win,position}=setup();win.history.pushState({commissioning:true});
 const dispose=nav.register('route-form',()=>{},null,{reuseCurrent:true});
 win.location.href='https://example.test/#commissioning/project/1';dispose();await Promise.resolve();assert.equal(position(),1);
});
test('a fragment navigation that inherits state still exposes the original screen URL',()=>{
 const {nav,win}=setup();const source=win.location.href;
 nav.register('task',()=>{});
 win.location.href='https://example.test/#settings/organizations';
 win.history.go(0);
 assert.equal(nav.currentUrl(),source,'The application must detect a new route even when the browser carries its old history.state');
});

test('a new fragment navigation does not run the Back discard guard',()=>{
 const {nav,win}=setup();let guards=0,closed=0;const source=win.location.href;
 nav.register('task',()=>closed++,()=>{guards++;return false;});
 win.history.pushState({...win.history.state});
 win.location.href='https://example.test/#settings/organizations';win.history.go(0);
 assert.equal(guards,0);assert.equal(closed,0);assert.equal(nav.isRestoring(),false);assert.equal(nav.currentUrl(),source);
 nav.clear();assert.equal(nav.hasLayers(),false);
});
