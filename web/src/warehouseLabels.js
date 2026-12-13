import QRCode from 'qrcode';

export async function makeLabel(item,organization) {
  const qr=await QRCode.toCanvas('LCW1:'+item.code,{errorCorrectionLevel:'M',margin:4,scale:12});
  const label=document.createElement('canvas');
  label.width=Math.max(650,qr.width+32);
  label.height=qr.height+160;
  const context=label.getContext('2d');
  context.fillStyle='#fff';
  context.fillRect(0,0,label.width,label.height);
  context.fillStyle='#000';
  context.textAlign='center';
  context.font='bold 27px sans-serif';
  context.fillText(item.name,label.width/2,40,label.width-30);
  context.font='22px sans-serif';
  context.fillText(item.article,label.width/2,72,label.width-30);
  context.drawImage(qr,(label.width-qr.width)/2,88);
  context.font='bold 18px sans-serif';
  context.fillText(organization,label.width/2,qr.height+112,label.width-30);
  context.font='16px monospace';
  context.fillText(item.code,label.width/2,qr.height+138,label.width-30);
  context.strokeStyle='#000';
  context.lineWidth=3;
  context.strokeRect(4.5,4.5,label.width-9,label.height-9);
  const blob=await new Promise((resolve,reject)=>{
    label.toBlob(result=>result?resolve(result):reject(new Error('PNG encoding failed')),'image/png');
  });
  const article=item.article.replace(/[^\p{L}\p{N}_.-]+/gu,'_');
  return new File([blob],'QR-'+article+'.png',{type:'image/png'});
}
