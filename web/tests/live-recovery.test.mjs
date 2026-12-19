import {test} from 'node:test';
import assert from 'node:assert/strict';
import {shouldRetryTicketOpen,nextReceiptPage} from '../src/liveRecovery.mjs';

test('notification opens retry on a transient transport or server failure',()=>{
 for(const error of [Error('offline'),{status:408},{status:429},{status:503}])assert.equal(shouldRetryTicketOpen(error),true);
 for(const status of [401,403,404])assert.equal(shouldRetryTicketOpen({status}),false);
});

test('older unread messages cannot starve the next page of receipts',()=>{
 const rows=Array.from({length:108},(_,i)=>({id:i+1,author:i%2?7:8,read_at:null}));
 assert.equal(nextReceiptPage(rows,7,108,0),1);
 assert.equal(nextReceiptPage(rows,7,108,51),51);
 assert.equal(nextReceiptPage(rows,7,108,101),101);
 assert.equal(nextReceiptPage(rows,7,108,108),1);
 assert.equal(nextReceiptPage(rows,7,1,0),null);
});
