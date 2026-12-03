import test from 'node:test';
import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';
import {appendChatText,takeChatShare} from '../src/chatShare.js';

const key='liftcontrol.chat-share.v1';
const source=readFileSync(new URL('../../backend/static/web/service-worker.js',import.meta.url),'utf8');
const manifest=JSON.parse(readFileSync(new URL('../../backend/static/web/manifest.webmanifest',import.meta.url),'utf8'));

function worker(form, headers={}, url='https://lift.example/share-to-chat/'){
 const request=new Request(url,{method:'POST',headers,body:form});
 const handlers={};let handled;
 runInNewContext(source,{
  self:{location:{origin:'https://lift.example'},addEventListener:(name,fn)=>handlers[name]=fn},
  URL,URLSearchParams,Response,TextDecoder,crypto:{randomUUID},
  fetch:()=>assert.fail('a share must not be written to the server')
 });
 handlers.fetch({request:{method:request.method,url:request.url,mode:'navigate',headers:request.headers,body:request.body},respondWith:result=>handled=result});
 return handled;
}

test('Android manifest accepts text and URL through the scoped POST route',()=>{
 assert.equal(manifest.share_target.action,'/share-to-chat/');
 assert.equal(manifest.share_target.method,'POST');
 assert.deepEqual(manifest.share_target.params,{title:'title',text:'text',url:'url'});
});
test('transfer stays out of URL, preserves text literally, and opens chat without sending',async()=>{
 const response=await worker(new URLSearchParams({text:'Сообщение </script> буквально',url:'https://example.com/info'}));
 assert.equal(response.status,200);
 assert.equal(response.headers.get('cache-control'),'no-store');
 assert.match(response.headers.get('content-security-policy'),/script-src 'nonce-/);
 const page=await response.text();
 const script=page.match(/<script nonce="[^"]+">([^]+)<\/script>/)[1];
 let route;const storage=new Map();
 runInNewContext(script,{sessionStorage:{setItem:(k,v)=>storage.set(k,v)},location:{replace:x=>route=x}});
 assert.equal(route,'/#chat');
 assert.equal(JSON.parse(storage.get(key)).body,'Сообщение </script> буквально\nhttps://example.com/info');
});
test('empty, oversize, and unrelated requests are not imported',async()=>{
 assert.equal((await worker(new URLSearchParams())).status,422);
 assert.equal((await worker(new URLSearchParams({text:'ш'.repeat(4001)}))).status,413);
 assert.equal((await worker(new URLSearchParams({text:'чужой'}),{'sec-fetch-site':'cross-site'})).status,422);
 assert.equal(worker(new URLSearchParams({text:'пример'}),{},'https://another.example/share-to-chat/'),undefined);
});
test('a share can only be consumed once and expires',()=>{
 for(const [created,expected] of [[1000,'Скопировано'],[0,null]]){
  const items=new Map([[key,JSON.stringify({created,body:'Скопировано'})]]);
  const store={getItem:k=>items.get(k)??null,removeItem:k=>items.delete(k)};
  assert.equal(takeChatShare(store,300500),expected);
  assert.equal(takeChatShare(store,300500),null);
 }
});
test('copy paste appends without replacing a draft and gives an actionable limit',()=>{
 assert.equal(appendChatText('Черновик','  Текст из MAX '),'Черновик\n\nТекст из MAX');
 assert.equal(appendChatText('Сохранить',' '),null);
 assert.throws(()=>appendChatText('а'.repeat(3999),'текст'),RangeError);
});
