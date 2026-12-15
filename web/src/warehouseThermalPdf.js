import {PDFDocument, PrintScaling} from 'pdf-lib';

const pointsPerMillimetre = 72 / 25.4;

export async function makeThermalPdf(file, {width, height, copies}) {
  const pdf = await PDFDocument.create();
  pdf.catalog.getOrCreateViewerPreferences().setPrintScaling(PrintScaling.None);
  pdf.setTitle(`QR-наклейка ${width} × ${height} мм`);

  const image = await pdf.embedPng(await file.arrayBuffer());
  const pageWidth = width * pointsPerMillimetre;
  const pageHeight = height * pointsPerMillimetre;
  const placement = {x:0,y:0,width:pageWidth,height:pageHeight};
  for (let copy = 0; copy < copies; copy++) {
    pdf.addPage([pageWidth, pageHeight]).drawImage(image, placement);
  }
  const bytes = await pdf.save({useObjectStreams:false});
  return new Blob([bytes], {type:'application/pdf'});
}
