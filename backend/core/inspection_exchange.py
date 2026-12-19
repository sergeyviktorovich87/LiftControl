"""Round-trip only the inspection date on existing elevator cards."""
from datetime import date, datetime
from io import BytesIO
from pathlib import PurePosixPath
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile
from zoneinfo import ZoneInfo

from defusedxml.common import DefusedXmlException
from django.core import signing
from django.db import transaction
from django.http import FileResponse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils.exceptions import InvalidFileException
from rest_framework.authentication import SessionAuthentication
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from .access import MemberAccess, admin_user, audit, org
from .models import Building, Elevator

SHEET = 'Освидетельствование'
HEADERS = ('Адрес', 'Подъезд / лифт', 'Заводской номер', 'Учётный номер', 'Следующее освидетельствование', 'Служебный код')
XLSX = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
ROW_SALT = 'liftcontrol.inspections.xlsx.row.v1'
PLAN_SALT = 'liftcontrol.inspections.xlsx.plan.v2'
MAX_ROWS = 5000
MAX_FILE = 5 * 1024**2
MAX_EXPANDED = 24 * 1024**2
PREVIEW_TTL = 30 * 60


def company_for(user):
    if not admin_user(user):
        raise PermissionDenied('Изменять даты освидетельствования может администратор организации.')
    return org(user)


def elevators_for(company):
    return Elevator.objects.filter(organization=company, active=True, deleted_at__isnull=True,
                                   building__deleted_at__isnull=True)


def date_text(value):
    return value.isoformat() if value else None


def identification(lift):
    return [lift.building.address, lift.entrance, lift.factory_number or '', lift.inventory_number]


@never_cache
@api_view(['GET'])
@authentication_classes([SessionAuthentication])
@permission_classes([MemberAccess])
def export(request):
    company = company_for(request.user)
    lifts = list(elevators_for(company).select_related('building')[:MAX_ROWS + 1])
    if len(lifts) > MAX_ROWS:
        raise ValidationError('В организации слишком много строк для одного файла Excel.')
    book = Workbook()
    sheet = book.active
    sheet.title = SHEET
    sheet.append(HEADERS)
    for cell in sheet[1]:
        cell.font = Font(bold=True, color='FFFFFF')
        cell.fill = PatternFill('solid', fgColor='243F5B')
    sheet.freeze_panes = 'A2'
    for column, width in zip('ABCDE', (35, 18, 19, 17, 33)):
        sheet.column_dimensions[column].width = width
    sheet.column_dimensions['F'].hidden = True
    sheet.column_dimensions['E'].number_format = 'dd.mm.yyyy'
    for number, lift in enumerate(lifts, 2):
        labels = identification(lift)
        token = signing.dumps([company.pk, lift.pk, date_text(lift.next_inspection_on), labels], salt=ROW_SALT)
        sheet.append([*labels, lift.next_inspection_on, token])
        for column in range(1, 5):
            sheet.cell(number, column).data_type = 's'
        sheet.cell(number, 5).number_format = 'dd.mm.yyyy'
    sheet.auto_filter.ref = f'A1:F{sheet.max_row}'
    output = BytesIO()
    book.save(output)
    output.seek(0)
    return FileResponse(output, as_attachment=True, filename='Освидетельствования.xlsx', content_type=XLSX)


def check_archive(upload):
    with ZipFile(upload) as archive:
        files = archive.infolist()
        names = {row.filename for row in files}
        if (len(files) > 128 or len(names) != len(files) or
                sum(row.file_size for row in files) > MAX_EXPANDED or
                any(row.flag_bits & 1 or row.filename.startswith('/') or '..' in PurePosixPath(row.filename).parts
                    for row in files)):
            raise ValueError('Недопустимый архив')
    upload.seek(0)


def read_date(cell):
    value = cell.value
    if cell.data_type == 'f':
        raise ValueError('Вставьте дату без формулы.')
    if isinstance(value, datetime):
        if value.time() != datetime.min.time():
            raise ValueError('Укажите дату без времени.')
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        for pattern in ('%d.%m.%Y', '%Y-%m-%d'):
            try:
                return datetime.strptime(value.strip(), pattern).date()
            except ValueError:
                continue
    raise ValueError('Укажите дату в формате ДД.ММ.ГГГГ.')


def parse_rows(upload, company):
    if not upload or upload.size > MAX_FILE or not upload.name.lower().endswith('.xlsx'):
        raise ValidationError('Выберите выгруженный файл .xlsx размером до 5 МБ.')
    try:
        check_archive(upload)
        workbook = load_workbook(upload, read_only=True, keep_links=False, data_only=False)
        try:
            if SHEET not in workbook.sheetnames:
                raise ValidationError('В файле нет листа «Освидетельствование».')
            sheet = workbook[SHEET]
            sheet.reset_dimensions()
            rows = sheet.iter_rows(min_col=1, max_col=6)
            if tuple(cell.value for cell in next(rows)) != HEADERS:
                raise ValidationError('Используйте заголовки из выгруженного файла Excel.')
            result, errors, seen = [], [], set()
            unchanged = 0
            today = timezone.localdate(timezone=ZoneInfo(company.timezone))
            for number, cells in enumerate(rows, 2):
                if number > MAX_ROWS + 1:
                    raise ValidationError('В Excel больше допустимых 5000 строк.')
                if not any(cell.value is not None for cell in cells):
                    continue
                try:
                    code = cells[5].value
                    if not isinstance(code, str) or len(code) > 2500:
                        raise ValueError('Отсутствует служебный код лифта.')
                    owner, lift_id, original, labels = signing.loads(code, salt=ROW_SALT)
                    if owner != company.pk:
                        raise ValueError('Строка относится к другой организации.')
                    if lift_id in seen:
                        raise ValueError('Лифт указан в файле дважды.')
                    seen.add(lift_id)
                    if [cell.value if cell.value is not None else '' for cell in cells[:4]] != labels:
                        raise ValueError('Изменены данные лифта. Восстановите их из исходного файла.')
                    cell = cells[4]
                    if cell.value is None or isinstance(cell.value, str) and not cell.value.strip():
                        unchanged += 1
                        continue
                    desired = read_date(cell)
                    if desired.isoformat() == original:
                        unchanged += 1
                        continue
                    if desired < today:
                        raise ValueError('Укажите сегодняшнюю или будущую дату.')
                    result.append((number, lift_id, original, desired.isoformat(), labels))
                except signing.BadSignature:
                    errors.append({'row': number, 'message': 'Служебный код повреждён.'})
                except ValueError as error:
                    errors.append({'row': number, 'message': str(error)})
            return result, errors, unchanged
        finally:
            workbook.close()
    except (BadZipFile, InvalidFileException, ElementTree.ParseError, DefusedXmlException, KeyError, IndexError, TypeError, ValueError, OverflowError, OSError, StopIteration):
        raise ValidationError('Не удалось прочитать файл. Сохраните его ещё раз как .xlsx.')


@never_cache
@api_view(['POST'])
@authentication_classes([SessionAuthentication])
@permission_classes([MemberAccess])
def preview(request):
    company = company_for(request.user)
    rows, errors, unchanged = parse_rows(request.FILES.get('file'), company)
    current = elevators_for(company).select_related('building').in_bulk(row[1] for row in rows)
    changes, plan = [], []
    for number, lift_id, original, desired, labels in rows:
        elevator = current.get(lift_id)
        if elevator is None:
            errors.append({'row': number, 'message': 'Лифт больше не обслуживается или недоступен.'})
        elif identification(elevator) != labels:
            errors.append({'row': number, 'message': 'Реквизиты лифта изменились. Выгрузите свежий файл.'})
        elif date_text(elevator.next_inspection_on) == desired:
            unchanged += 1
        elif date_text(elevator.next_inspection_on) != original:
            errors.append({'row': number, 'message': 'Дата изменилась в карточке. Выгрузите свежий файл.'})
        else:
            changes.append({'row': number, 'address': labels[0], 'lift': ' · '.join(filter(None, labels[1:])),
                            'before': original, 'after': desired})
            plan.append([lift_id, original, desired, labels])
    token = signing.dumps([company.pk, request.user.pk, plan], salt=PLAN_SALT, compress=True) if plan and not errors else None
    return Response({'changes': changes, 'unchanged': unchanged, 'errors': errors, 'token': token})


@never_cache
@api_view(['POST'])
@authentication_classes([SessionAuthentication])
@permission_classes([MemberAccess])
def apply(request):
    company = company_for(request.user)
    token = request.data.get('token')
    if not isinstance(token, str) or len(token) > 1024**2:
        raise ValidationError('Сначала проверьте Excel.')
    try:
        owner, actor, plan = signing.loads(token, salt=PLAN_SALT, max_age=PREVIEW_TTL)
    except signing.BadSignature:
        raise ValidationError('Проверка устарела. Загрузите файл ещё раз.')
    if owner != company.pk or actor != request.user.pk:
        raise PermissionDenied('Проверка относится к другому пользователю или организации.')

    today = timezone.localdate(timezone=ZoneInfo(company.timezone))
    with transaction.atomic():
        ids = [row[0] for row in plan]
        # Lock buildings first, matching card edits, so addresses cannot change during apply.
        buildings = list(Building.objects.select_for_update().filter(
            pk__in=elevators_for(company).filter(pk__in=ids).values('building_id'),
        ).order_by('pk').values_list('pk', flat=True))
        lifts = (elevators_for(company).filter(building_id__in=buildings).select_related('building')
                 .select_for_update(of=('self',)).order_by('pk').in_bulk(ids))
        updated = []
        for lift_id, original, desired, labels in plan:
            lift = lifts.get(lift_id)
            value = date.fromisoformat(desired)
            if lift is None or identification(lift) != labels or (date_text(lift.next_inspection_on) not in (original, desired)):
                raise ValidationError('Карточки изменились после проверки. Загрузите файл ещё раз.')
            if lift.next_inspection_on == value:
                continue
            if value < today:
                raise ValidationError('Одна из дат уже прошла. Проверьте файл ещё раз.')
            lift.next_inspection_on = value
            updated.append(lift)
        Elevator.objects.bulk_update(updated, ['next_inspection_on'])
        if updated:
            audit(request.user, 'lift_inspection.import', details={
                'changes': [{'id': lift.pk, 'date': date_text(lift.next_inspection_on)} for lift in updated],
            })
    return Response({'updated': len(updated)})
