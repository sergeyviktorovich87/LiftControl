import test from 'node:test';
import assert from 'node:assert/strict';
import {lockBodyScroll} from '../src/scrollLock.js';
test('closing a parent before its child restores scrolling after both close',()=>{
 const body={style:{overflow:'auto'}},parent=lockBodyScroll(body),child=lockBodyScroll(body);
 parent();assert.equal(body.style.overflow,'hidden');child();assert.equal(body.style.overflow,'auto');
});
test('releasing the same screen twice cannot unlock a different open screen',()=>{
 const body={style:{overflow:''}},one=lockBodyScroll(body),two=lockBodyScroll(body);
 one();one();assert.equal(body.style.overflow,'hidden');two();assert.equal(body.style.overflow,'');
});
test('independent documents and subsequent sessions preserve their own overflow',()=>{
 const body={style:{overflow:'scroll'}},other={style:{overflow:''}},one=lockBodyScroll(body),two=lockBodyScroll(other);
 one();assert.equal(body.style.overflow,'scroll');assert.equal(other.style.overflow,'hidden');two();
 const next=lockBodyScroll(body);next();assert.equal(body.style.overflow,'scroll');
});
