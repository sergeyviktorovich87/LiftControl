// Display-only: TicketCreate generates a kind prefix plus the first 170
// characters of the description's first line. Suppress only an exact
// duplicate of that summary (or the full description), never another cause.
// Keep the original text for display; normalize only the comparison.
// Codes can differ by case, and line breaks may separate different faults.
// Only equivalent CRLF and LF and intra-line horizontal spacing are ignored.
const comparison=value=>value.replace(/\r\n/g,'\n').split('\n')
 .map(line=>line.replace(/[\t\p{Zs}]+/gu,' ').replace(/^ | $/g,'')).join('\n');

export function ticketDetailCopy(ticket){
 const title=String(ticket.title??''),description=String(ticket.description??'');
 let heading=title.trim()?title:'Описание заявки';
 if(description.trim()){
  const normalizedDescription=comparison(description);
  const normalizedTitle=comparison(title);
  const generated=normalizedTitle.match(/^(Неисправность|Обращение|Застревание): *([\s\S]+)$/u);
  // Match precisely the creation form's first-line, 170-code-unit summary.
  // Never suppress an arbitrary prefix, suffix or a changed code.
  const generatedSummary=comparison(description.trim().replace(/\r\n/g,'\n').split('\n')[0].slice(0,170));
  if(generated&&(comparison(generated[2])===normalizedDescription||comparison(generated[2])===generatedSummary)){
   heading=generated[1];
  }else if(normalizedTitle===normalizedDescription){
   heading='Описание заявки';
  }
 }
 return {heading,description:description.trim()?description:'Описание не указано.'};
}
