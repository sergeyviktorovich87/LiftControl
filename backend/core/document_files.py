"""Keep uploaded documents private and preview only validated PDFs."""
import re
from pathlib import PurePosixPath

from django.http import FileResponse
from rest_framework.exceptions import NotFound, ValidationError

from .uploads import MAX_FILE_BYTES, MAX_FILE_MB


def document_extension(name):
    suffix = PurePosixPath(name).suffix.lower()
    return suffix if re.fullmatch(r'\.[a-z0-9]{1,12}', suffix) else ''


def validate_document_upload(upload):
    if not upload or not 0 < upload.size <= MAX_FILE_BYTES:
        raise ValidationError(f'Выберите непустой файл до {MAX_FILE_MB} МБ.')
    extension = document_extension(upload.name)
    signature = upload.read(5)
    upload.seek(0)
    if extension == '.pdf' and signature != b'%PDF-':
        raise ValidationError('Повреждённый PDF или неверное расширение файла.')
    if not extension:
        extension = '.pdf' if signature == b'%PDF-' else '.bin'
    upload.name = 'document' + extension
    return upload


def is_pdf_document(doc):
    # Older uploads have no stored suffix and were restricted to PDFs.
    return document_extension(doc.file.name) in ('', '.pdf')


def document_file_response(doc, *, attachment):
    pdf = is_pdf_document(doc)
    suffix = '.pdf' if pdf else document_extension(doc.file.name)
    title = re.sub(r'[\x00-\x1f\x7f/\\]', '_', doc.title).strip(' .') or f'document-{doc.pk}'
    filename = title if title.lower().endswith(suffix) else title + suffix
    try:
        file = doc.file.open('rb')
    except (FileNotFoundError, ValueError):
        raise NotFound('Файл документа отсутствует.')
    response = FileResponse(file, filename=filename, as_attachment=attachment or not pdf,
                            content_type='application/pdf' if pdf else 'application/octet-stream')
    response['Cache-Control'] = 'private, no-store'
    response['X-Content-Type-Options'] = 'nosniff'
    if not pdf:
        response['Content-Security-Policy'] = "default-src 'none'; sandbox"
    return response
