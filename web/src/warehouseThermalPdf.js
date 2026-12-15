import {PDFDocument, PrintScaling} from 'pdf-lib';

const pointsPerMillimetre = 72 / 25.4;
const insetMm = 1.5;

export async function makeThermalPdf(file, {width, height, copies}) {
  const pdf = await PDFDocument.create();
  pdf.catalog.getOrCreateViewerPreferences().setPrintScaling(PrintScaling.None);
  pdf.setTitle(`QR-наклейка ${width} × ${height} мм`);

  const image = await pdf.embedPng(await file.arrayBuffer());
  const pageWidth = width * pointsPerMillimetre;
  const pageHeight = height * pointsPerMillimetre;
  const picture = image.scaleToFit(
    Math.min(width - 2 * insetMm, 76) * pointsPerMillimetre,
    (height - 2 * insetMm) * pointsPerMillimetre,
  );
  const placement = {
    ...picture,
    x: (pageWidth - picture.width) / 2,
    y: (pageHeight - picture.height) / 2,
  };
  for (let copy = 0; copy < copies; copy++) {
    pdf.addPage([pageWidth, pageHeight]).drawImage(image, placement);
  }
  const bytes = await pdf.save({useObjectStreams:false});
  return new Blob([bytes], {type:'application/pdf'});
}
