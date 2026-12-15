import qz from 'qz-tray';

const dotsPerMm = 8;
const insetMm = 1.5;
const printHeadWidthMm = 76;
const printerName = /xprinter|\bxp[\s_-]*365b\b/i;
let connecting;

async function connect() {
  if (connecting) return connecting;
  if (qz.websocket.isActive()) return;
  connecting = qz.websocket.connect({
    host: ['localhost'],
    usingSecure: true,
    port: {secure: [8181, 8282, 8383, 8484], insecure: []},
  }).finally(() => { connecting = null; });
  await connecting;
}

export async function findXprinters() {
  await connect();
  return (await qz.printers.find()).filter(name => printerName.test(name));
}

export function makeXprinterJob(image, {width, height, copies, gap}) {
  if (![width, height, gap].every(Number.isFinite) || width < 20 || width > 82 ||
      height < 20 || height > 300 || gap < 0 || gap > 10 ||
      !Number.isInteger(copies) || copies < 1 || copies > 100) {
    throw new RangeError('Invalid label size, gap or copies');
  }
  const printableWidth = Math.min(width,printHeadWidthMm);
  const scale = Math.min(
    (printableWidth - 2 * insetMm) * dotsPerMm / image.width,
    (height - 2 * insetMm) * dotsPerMm / image.height,
  );
  const inkWidth = Math.floor(image.width * scale);
  const inkHeight = Math.floor(image.height * scale);
  const stride = Math.ceil(inkWidth / 8);
  const canvas = document.createElement('canvas');
  canvas.width = stride * 8;
  canvas.height = inkHeight;
  const context = canvas.getContext('2d', {alpha:false});
  context.fillStyle = '#fff';
  context.fillRect(0, 0, canvas.width, canvas.height);
  context.drawImage(image, 0, 0, inkWidth, inkHeight);

  const pixels = context.getImageData(0, 0, canvas.width, canvas.height).data;
  const bitmap = new Uint8Array(stride * inkHeight).fill(255);
  // TSPL uses a clear bit for a dot and stores each row most significant bit first.
  for (let dot = 0; dot < pixels.length / 4; dot++) {
    if (pixels[dot * 4] < 128) bitmap[dot >> 3] &= ~(128 >> (dot & 7));
  }
  const x = Math.floor((printableWidth * dotsPerMm - inkWidth) / 2);
  const y = Math.floor((height * dotsPerMm - inkHeight) / 2);
  const rows = [
    `SIZE ${width} mm,${height} mm`,
    `GAP ${gap} mm,0 mm`,
    'DIRECTION 1,0',
    'REFERENCE 0,0',
    'CLS',
    `BITMAP ${x},${y},${stride},${inkHeight},0,`,
  ];
  const head = new TextEncoder().encode(rows.join('\r\n'));
  const tail = new TextEncoder().encode(`\r\nPRINT 1,${copies}\r\n`);
  const job = new Uint8Array(head.length + bitmap.length + tail.length);
  job.set(head);
  job.set(bitmap, head.length);
  job.set(tail, head.length + bitmap.length);
  return job;
}

export async function printOnXprinter(printer, file, options) {
  if (!printerName.test(printer)) throw new Error('Unsupported printer');
  const image = await createImageBitmap(file);
  let job;
  try {
    job = makeXprinterJob(image, options);
  } finally {
    image.close();
  }
  const chunks = [];
  for (let offset = 0; offset < job.length; offset += 8192) {
    chunks.push(String.fromCharCode(...job.subarray(offset, offset + 8192)));
  }
  await connect();
  const config = qz.configs.create(printer, {jobName:'LiftControl QR'});
  await qz.print(config, [{type:'raw', format:'command', flavor:'base64', data:btoa(chunks.join(''))}]);
}
