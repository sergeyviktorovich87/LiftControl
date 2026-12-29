"""Presentation only: Web Push dispatch notices share the same authenticated copy.

Do not infer a stopped lift, passenger count, floor, or assignment from free text.
Delivery eligibility, alarm acknowledgement, and event routing live elsewhere.
"""
import re

from .notification_preferences import NEW_TICKET_EVENTS, auto_accepted_creation


def _text(value):
    return str(value or '').strip()


def _key(value):
    return ' '.join(_text(value).split()).casefold().rstrip(' .!?')


def _subject(title):
    title = _text(title)
    match = re.match(r'^(Неисправность|Обращение|Застревание|Ремонт)\s*[:—–-]\s*(.+)$', title, re.IGNORECASE | re.DOTALL)
    return (match.group(2).strip(), True) if match else (title, False)


def _entrance(value):
    value = _text(value)
    return value if value.casefold().startswith('подъезд') else f'Подъезд {value}' if value else ''


def _location(ticket):
    """Card designation, not an internal ID. Do not mix in foreign lift details."""
    hint = _entrance(ticket.entrance_hint)
    labels = []
    if ticket.elevator_id:
        lifts = [ticket.elevator, ticket.second_elevator, *ticket.extra_elevators.all()]
        seen = set()
        for lift in filter(None, lifts):
            if lift.pk in seen or lift.organization_id != ticket.organization_id:
                continue
            seen.add(lift.pk)
            designation = _text(lift.entrance)
            entrance = ''
            if designation.casefold() in ('правый', 'левый'):
                entrance, label = hint, f'{designation.capitalize()} лифт'
            elif lift.entrance_kind == 'LIFT' and designation:
                entrance = hint
                label = designation if designation.casefold().startswith('лифт') else f'Лифт №{designation}'
            else:
                entrance = _entrance(designation) or hint
                label = (f'Зав. №{lift.factory_number}' if lift.factory_number else
                         f'Учётный №{lift.inventory_number}' if lift.inventory_number else '')
                # A known entrance identifies the card even when no serial exists.
                if not entrance and not label:
                    label = 'Номер лифта не указан'
            labels.append(' · '.join(filter(None, (entrance, label))))
    elif ticket.building_id:
        labels.append(' · '.join(filter(None, (hint, 'Лифт не уточнён'))))
    return ' / '.join(filter(None, labels))


def dispatch_content(event):
    ticket = event.ticket
    subject, generated_prefix = _subject(ticket.title)
    subject_key = _key(subject)
    description = _text(ticket.description)
    desc_lines = [line.strip() for line in description.splitlines() if line.strip()]
    active_alarm = (ticket.priority == 'ENTRAPMENT' and event.action in NEW_TICKET_EVENTS
                    and ticket.status not in ('DONE', 'CANCELED'))
    ordinary_work = event.action in ('accepted', 'resumed') or auto_accepted_creation(event)
    event_titles = {
        'completed': '🟢 Выполнена', 'canceled': 'Отменена',
        'reassigned': '🔵 Изменён исполнитель', 'stopped': '🔵 Лифт остановлен',
        'long_repair': '🔵 Длительный ремонт',
    }
    generic = {'неисправность', 'ремонт', 'обращение', 'застревание', 'новая заявка'}
    alarm_redundant = {'застревание', 'застряли люди', 'люди в кабине', 'застревание: люди в кабине'}
    used_subject = ''
    if active_alarm:
        title = '🔴 Застряли люди'
    elif ordinary_work:
        title = '🟢 В работе'
    elif event.action in event_titles:
        title = event_titles[event.action]
    elif ticket.priority == 'ENTRAPMENT' and ticket.status not in ('DONE', 'CANCELED'):
        # Other authorized entrapment updates still identify the safety subject.
        title = '🔴 Застряли люди'
    else:
        if subject_key in ('не работает', 'лифт не работает', 'не работает лифт'):
            used_subject = subject
            title = '🔵 Не работает'
        elif subject and subject_key not in generic and len(subject) <= 95 and '\n' not in subject:
            used_subject = subject
            title = '🔵 ' + subject
        elif subject_key in ('обращение',):
            title = '🔵 Обращение'
        else:
            title = '🔵 Неисправность'
    lines = [_text(ticket.location_address) or 'Без адреса', _location(ticket)]
    seen = {_key(value) for value in lines if value}
    if used_subject:
        seen.add(_key(used_subject))
    if title == '🔵 Не работает':
        seen.update(('не работает', 'лифт не работает', 'не работает лифт'))
    if active_alarm:
        seen.update(alarm_redundant)
    if subject_key not in generic and subject_key not in seen:
        # The PWA generates a title from the first up-to-170 description chars.
        # Keep the complete description, not its redundant synthesized prefix.
        generated_summary = generated_prefix and desc_lines and _key(desc_lines[0]).startswith(subject_key)
        if not generated_summary:
            lines.append(subject)
            seen.add(subject_key)
    for value in [*desc_lines, _text(event.reason)]:
        key = _key(value)
        if key and key not in seen:
            lines.append(value)
            seen.add(key)
    if ticket.assigned_to_id and ticket.assigned_to.organization_id == ticket.organization_id and _text(ticket.assigned_to.full_name):
        label = 'Исполнитель: ' + _text(ticket.assigned_to.full_name)
        if _key(label) not in seen:
            lines.append(label)
    floor = _text(ticket.floor_hint)
    if floor:
        label = floor if floor.casefold().startswith('этаж') else 'Этаж: ' + floor
        if _key(label) not in seen:
            lines.append(label)
    return {'title': title, 'body': '\n'.join(filter(None, lines))}
