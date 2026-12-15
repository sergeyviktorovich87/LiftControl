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
  return labelFile(label,item.article);
}

async function labelFile(label,article){
  const blob=await new Promise((resolve,reject)=>{
    label.toBlob(result=>result?resolve(result):reject(new Error('PNG encoding failed')),'image/png');
  });
  const filename=article.replace(/[^\p{L}\p{N}_.-]+/gu,'_');
  return new File([blob],'QR-'+filename+'.png',{type:'image/png'});
}

function wrapLabelText(context,text,width){
  const lines=[];
  let line='';
  for(const word of text.trim().split(/\s+/)){
    const next=line?`${line} ${word}`:word;
    if(line&&context.measureText(next).width>width){
      lines.push(line);
      line=word;
    }else line=next;
  }
  if(line)lines.push(line);
  return lines;
}

function drawLabelText(context,item,organization,box){
  const {x,y,width,height}=box;
  const font=(size,bold=true)=>{context.font=`${bold?'bold ':''}${size}px sans-serif`;};
  const caption=Math.min(18,Math.max(11,Math.floor(width/12)));
  font(caption);
  context.fillText(organization.toLocaleUpperCase('ru'),x,y,width);
  const divider=y+caption+10;
  context.fillRect(x,divider,Math.round(width*.83),Math.max(1,Math.floor(caption/8)));
  const start=divider+Math.min(33,Math.max(8,Math.floor(height/8)));
  const available=y+height-start;
  const product=item.name.match(/^([^A-Za-z]+?)\s+([A-Za-z][A-Za-z0-9._-]*)(?:\s+(.+))?$/);
  if(product&&width>=180&&available>=120){
    font(25);
    context.fillText(product[1],x,start,width);
    font(35);
    context.fillText(product[2],x,start+39,width);
    if(product[3]){
      font(21,false);
      const lines=wrapLabelText(context,product[3],width);
      const step=27;
      const limit=Math.max(1,Math.floor((available-88)/step)+1);
      lines.slice(0,limit).forEach((line,i)=>{
        context.fillText(i===limit-1&&lines.length>limit?line+'…':line,x,start+88+i*step,width);
      });
    }
    return;
  }
  let size=Math.min(29,Math.max(11,Math.floor(width/8)));
  font(size);
  let lines=wrapLabelText(context,item.name,width);
  while(size>11&&lines.length*Math.ceil(size*1.25)>available){
    font(--size);
    lines=wrapLabelText(context,item.name,width);
  }
  const step=Math.ceil(size*1.25);
  const limit=Math.max(1,Math.floor(available/step));
  lines.slice(0,limit).forEach((line,i)=>{
    context.fillText(i===limit-1&&lines.length>limit?line+'…':line,x,start+i*step,width);
  });
}

export async function makeThermalLabel(item,organization,widthMm,heightMm){
  const label=document.createElement('canvas');
  label.width=Math.round(widthMm*8);
  label.height=Math.round(heightMm*8);
  const width=Math.min(label.width,76*8),height=label.height;
  const context=label.getContext('2d',{alpha:false});
  context.fillStyle='#fff';
  context.fillRect(0,0,label.width,height);
  context.fillStyle='#000';
  context.textBaseline='top';
  const data='LCW1:'+item.code;
  const columns=QRCode.create(data,{errorCorrectionLevel:'M'}).modules.size+8;
  const horizontal=width>=280&&height>=200&&width>=height*1.1;
  const side=horizontal?Math.min(width*.43,height-24):Math.min(width-12,height*.59);
  const scale=Math.max(2,Math.floor(side/columns));
  const qr=await QRCode.toCanvas(data,{errorCorrectionLevel:'M',margin:4,scale});
  const qrX=horizontal?width-qr.width-12:Math.floor((width-qr.width)/2);
  const qrY=horizontal?Math.floor((height-qr.height)/2):height-qr.height-4;
  context.drawImage(qr,qrX,qrY);
  if(horizontal)drawLabelText(context,item,organization,{x:24,y:35,width:qrX-60,height:height-69});
  else{
    const textWidth=width-24;
    let size=Math.min(26,Math.max(10,Math.floor(qrY/6)));
    context.font=`bold ${size}px sans-serif`;
    let lines=wrapLabelText(context,item.name,textWidth);
    while(size>10&&lines.length*(size+3)>qrY-10){
      context.font=`bold ${--size}px sans-serif`;
      lines=wrapLabelText(context,item.name,textWidth);
    }
    const step=size+3,limit=Math.max(1,Math.floor((qrY-8)/step));
    lines.slice(0,limit).forEach((line,i)=>context.fillText(
      i===limit-1&&lines.length>limit?line+'…':line,12,8+i*step,textWidth,
    ));
  }
  // Use the same monochrome raster on screen, in PDF and on the thermal head.
  const image=context.getImageData(0,0,label.width,label.height);
  const pixels=image.data;
  for(let offset=0;offset<pixels.length;offset+=4){
    const luminance=299*pixels[offset]+587*pixels[offset+1]+114*pixels[offset+2];
    const value=luminance>=128000?255:0;
    pixels[offset]=value;
    pixels[offset+1]=value;
    pixels[offset+2]=value;
  }
  context.putImageData(image,0,0);
  return labelFile(label,item.article);
}
