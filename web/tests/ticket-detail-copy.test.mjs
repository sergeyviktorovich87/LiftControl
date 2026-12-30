import assert from 'node:assert/strict';
import test from 'node:test';
import {ticketDetailCopy} from '../src/ticketDetailCopy.mjs';

const check=(title,description,heading,body)=>assert.deepEqual(ticketDetailCopy({title,description}),{heading,description:body});
test('generated fault title repeats its full description only once',()=>{
 check('Неисправность: Кабина остановилась','Кабина остановилась','Неисправность','Кабина остановилась');
});
test('new-line and 170-character generated summaries use the entire description',()=>{
 const first='Длинная строка '+ 'проверка '.repeat(24), full=first+'\nДополнительное наблюдение: освещение включено.';
 check('Неисправность: '+first.slice(0,170),full,'Неисправность',full);
 check('Обращение: Первая строка','Первая строка\nВторая строка','Обращение','Первая строка\nВторая строка');
});
test('redundancy comparison disregards horizontal whitespace without changing case',()=>{
 check('Неисправность:  Кабина\t остановилась  ',' Кабина остановилась ','Неисправность',' Кабина остановилась ');
 check('Неисправность: Ошибка eA','Ошибка EA','Неисправность: Ошибка eA','Ошибка EA');
 check('Проверка eA','Проверка EA','Проверка eA','Проверка EA');
});
test('distinct line structure remains visible while CRLF and LF are equivalent',()=>{
 check('Неисправность: Код E\nA','Код E A','Неисправность: Код E\nA','Код E A');
 check('Неисправность: Код E A','Код E\nA','Неисправность: Код E A','Код E\nA');
 check('Неисправность: Код E\r\nA','Код E\nA','Неисправность','Код E\nA');
 check('Код E\nA','Код E A','Код E\nA','Код E A');
 check('Неисправность:\nКод EA','Код EA','Неисправность:\nКод EA','Код EA');
});
test('a different suffix or partial first line is never treated as generated copy',()=>{
 const first='Тест '+ '0123456789'.repeat(25),full=first+'\nДругая строка';
 const prefix='Неисправность: ';
 check(prefix+first.slice(0,170)+'X',full,prefix+first.slice(0,170)+'X',full);
 check(prefix+first.slice(0,169),full,prefix+first.slice(0,169),full);
 check(prefix+first.slice(0,170),full,'Неисправность',full);
});
test('urgent title maintains the explicit entrapment label in display',()=>{
 check('Застревание: Требуется помощь','Требуется помощь','Застревание','Требуется помощь');
});
test('distinct edited descriptions and titles remain visible',()=>{
 check('Неисправность: Кабина остановилась','Кабина движется','Неисправность: Кабина остановилась','Кабина движется');
 check('Проверить привод','Привод перегревается','Проверить привод','Привод перегревается');
 check('Неисправность: Ошибка 1','Ошибка 10','Неисправность: Ошибка 1','Ошибка 10');
 check('Неисправность: Кабина не движется!','Кабина не движется?','Неисправность: Кабина не движется!','Кабина не движется?');
});
test('exact unprefixed duplicates use a neutral heading',()=>{
 check('Проверка кабины','Проверка кабины','Описание заявки','Проверка кабины');
});
test('blank title or description never hides remaining text',()=>{
 check('Неисправность: Кабина остановилась','   ','Неисправность: Кабина остановилась','Описание не указано.');
 check('  ','Подсветка не работает','Описание заявки','Подсветка не работает');
 check(null,null,'Описание заявки','Описание не указано.');
});
