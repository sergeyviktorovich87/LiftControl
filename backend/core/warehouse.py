"""Organization-scoped stock, reservations and immutable movement records."""
import logging

from django.db import transaction
from django.db.models import Q, Sum, Value
from django.db.models.functions import Coalesce
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError
from rest_framework.response import Response

from .access import MemberAccess, admin_user, audit, membership, memberships, org
from .models import (
    Elevator, Membership, Organization, PartRequest, Technician, Ticket,
    WarehouseHolding, WarehouseItem, WarehouseMovement, WarehouseReservation,
)
from .ticket_flow import can_complete_ticket

logger = logging.getLogger(__name__)
K = WarehouseMovement.Kind
LIMIT = 999_999_999


class Conflict(APIException):
    status_code = 409
    default_detail = 'Остаток изменился. Обновите карточку и проверьте количество.'


class ItemForm(serializers.Serializer):
    name = serializers.CharField(max_length=180)
    article = serializers.CharField(max_length=80)
    compatibility = serializers.CharField(max_length=180, required=False, allow_blank=True)
    location = serializers.CharField(max_length=100, required=False, allow_blank=True)
    minimum = serializers.IntegerField(min_value=0, max_value=LIMIT, required=False)

    def validate_article(self, article):
        article = article.upper()
        if len(article) > 80:
            raise ValidationError('Длина артикула должна быть до 80 символов.')
        return article


class MovementForm(serializers.Serializer):
    token = serializers.UUIDField()
    kind = serializers.ChoiceField(choices=K.choices)
    quantity = serializers.IntegerField(min_value=0, max_value=LIMIT, required=False)
    revision = serializers.IntegerField(min_value=0, max_value=2**31-1, required=False)
    technician = serializers.IntegerField(min_value=1, max_value=2**63-1, required=False)
    request = serializers.IntegerField(min_value=1, max_value=2**63-1, required=False)
    ticket = serializers.IntegerField(min_value=1, max_value=2**63-1, required=False)
    elevator = serializers.IntegerField(min_value=1, max_value=2**63-1, required=False)
    note = serializers.CharField(max_length=300, allow_blank=True, required=False)

    def validate(self, attrs):
        kind = attrs['kind']
        required = {
            K.COUNT: {'quantity', 'revision', 'note'}, K.ISSUE: {'quantity', 'technician'},
            K.TRANSFER: {'quantity', 'technician'},
            K.INSTALL: {'quantity', 'elevator', 'ticket'}, K.RESERVE: {'request'},
            K.RELEASE: {'request'}, K.CLAIM: {'request'},
        }.get(kind, {'quantity'})
        if required - attrs.keys() or set(self.initial_data) - (required | {'kind', 'token', 'note'}):
            raise ValidationError('Проверьте поля складской операции.')
        if kind == K.COUNT and not attrs['note']:
            raise ValidationError('Укажите основание пересчёта.')
        if kind != K.COUNT and attrs.get('quantity') == 0:
            raise ValidationError('Количество должно быть больше нуля.')
        return attrs


def member_technician(member):
    if (member and member.role == Membership.Role.MECHANIC and member.technician
            and member.technician.active and member.organization_id == member.technician.organization_id):
        return member.technician
    return None


def can_receive(user, organization_id):
    """Check receipt permission for this warehouse only, without org fallback."""
    if not user.is_active:
        return False
    if user.is_superuser:
        return True
    member = memberships(user).filter(organization_id=organization_id, user__is_active=True).first()
    if not member or (member.technician_id and member.technician.organization_id != organization_id):
        return False
    return member.role == Membership.Role.ADMIN or bool(
        member_technician(member) and member.can_warehouse_receive
    )


def transfer_targets(organization, sender):
    return Technician.objects.filter(
        organization=organization, active=True, membership__organization=organization,
        membership__role=Membership.Role.MECHANIC, membership__active=True, membership__user__is_active=True,
    ).exclude(pk=sender.pk)


def active_items(organization):
    return WarehouseItem.objects.filter(organization=organization, deleted_at__isnull=True)


def chat_snapshot(organization, code):
    item = active_items(organization).filter(code=code).first()
    if not item:
        raise ValidationError({'warehouse_item': 'Запчасть отсутствует в выбранной организации.'})
    return {
        'code': str(item.code), 'title': item.name, 'article': item.article,
        'available': item.on_hand - item.reserved,
    }


def item_rows(organization, technician):
    own = Q(holdings__technician=technician) if technician else Q(holdings__pk__isnull=True)
    return active_items(organization).annotate(
        held=Coalesce(Sum('holdings__quantity'), Value(0)),
        mine=Coalesce(Sum('holdings__quantity', filter=own), Value(0)),
    )


def item_data(row):
    return {
        'id': row.pk, 'code': row.code, 'name': row.name, 'article': row.article,
        'compatibility': row.compatibility, 'location': row.location, 'minimum': row.minimum,
        'on_hand': row.on_hand, 'reserved': row.reserved, 'available': row.on_hand-row.reserved,
        'held': row.held, 'mine': row.mine, 'revision': row.revision, 'qr_created': row.qr_created,
        'photo': (f'/api/warehouse/items/{row.code}/photo/?organization={row.organization_id}&v={row.photo_id}'
                  if row.photo_id else None),
    }


def save_item(request, organization, technician, item=None):
    if not admin_user(request.user):
        raise PermissionDenied()
    form = ItemForm(data=request.data, partial=item is not None)
    form.is_valid(raise_exception=True)
    fields = form.validated_data
    with transaction.atomic():
        Organization.objects.select_for_update(no_key=True).get(pk=organization.pk)
        others = active_items(organization).exclude(pk=item.pk if item else None)
        if 'article' in fields and others.filter(article=fields['article']).exists():
            raise ValidationError('Этот артикул уже есть в организации.')
        if item:
            get_object_or_404(active_items(organization), pk=item.pk)
            active_items(organization).filter(pk=item.pk).update(**fields)
        else:
            item = WarehouseItem.objects.create(organization=organization, **fields)
        audit(request.user, 'warehouse.item.save', item.pk, {'fields': sorted(fields)})
        current = item_data(item_rows(organization, technician).get(pk=item.pk))
    return Response(current, status=201 if request.method == 'POST' else 200)


@api_view(['GET', 'POST'])
@permission_classes([MemberAccess])
def items(request):
    organization = org(request.user)
    technician = member_technician(membership(request.user))
    if request.method == 'POST':
        return save_item(request, organization, technician)
    can_manage = admin_user(request.user)
    reserves = WarehouseReservation.objects.select_related('item', 'technician').filter(
        item__organization=organization, item__deleted_at__isnull=True)
    if not can_manage:
        reserves = reserves.filter(technician=technician)
    return Response({'items': [item_data(row) for row in item_rows(organization, technician)],
                     'can_self_issue': bool(technician), 'can_manage': can_manage,
                     'can_receive': can_receive(request.user, organization.pk),
                     'transfer_targets': (list(transfer_targets(organization, technician).values('id', 'full_name'))
                                          if technician else []),
                     'reservations': [{'request': row.request_id, 'item': row.item_id, 'name': row.item.name,
                                       'quantity': row.quantity, 'technician': row.technician.full_name}
                                      for row in reserves.order_by('request_id')]})


@transaction.atomic
def delete_item(user, organization, code):
    if not admin_user(user):
        raise PermissionDenied()
    Organization.objects.select_for_update(no_key=True).get(pk=organization.pk)
    item = get_object_or_404(WarehouseItem, organization=organization, code=code)
    if not item.deleted_at:
        if item.on_hand or item.reserved or item.holdings.filter(quantity__gt=0).exists():
            raise Conflict('Удалить карточку можно только при нулевом остатке на складе и у механиков и без резерва.')
        item.deleted_at = timezone.now()
        item.save(update_fields=['deleted_at'])
        audit(user, 'warehouse.item.delete', item.pk, {'article': item.article})
    return Response(status=204)


@api_view(['GET', 'PATCH', 'DELETE'])
@permission_classes([MemberAccess])
def item_detail(request, code):
    organization = org(request.user)
    if request.method == 'DELETE':
        return delete_item(request.user, organization, code)
    technician = member_technician(membership(request.user))
    row = get_object_or_404(item_rows(organization, technician), code=code)
    if request.method == 'PATCH':
        return save_item(request, organization, technician, row)
    data = item_data(row)
    if admin_user(request.user):
        data['holders'] = [{'id': h.technician_id, 'name': h.technician.full_name, 'quantity': h.quantity}
                           for h in row.holdings.filter(quantity__gt=0).select_related('technician')
                           .order_by('technician__full_name')]
    return Response(data)


@api_view(['GET', 'POST'])
@permission_classes([MemberAccess])
def photo(request, code):
    organization = org(request.user)
    if request.method == 'GET':
        row = get_object_or_404(active_items(organization).select_related('photo'), code=code)
        if not row.photo or row.photo.organization_id != organization.pk or not row.photo.preview:
            raise Http404
        try:
            content = row.photo.preview.open('rb')
        except FileNotFoundError as error:
            raise Http404 from error
        response = FileResponse(content, content_type='image/webp')
        response['Cache-Control'] = 'private, no-store'
        return response
    if not admin_user(request.user):
        raise PermissionDenied()
    file = request.FILES.get('file')
    if file is None or not 0 < file.size <= 10 * 1024 * 1024:
        raise ValidationError('Выберите фото JPEG, PNG или WebP до 10 МБ.')
    from .media_vault import atomic_media, ingest
    with atomic_media():
        Organization.objects.select_for_update(no_key=True).get(pk=organization.pk)
        row = get_object_or_404(active_items(organization), code=code)
        asset = ingest(request.user, file, video=False, organization=organization)
        WarehouseItem.objects.filter(pk=row.pk).update(photo=asset)
        audit(request.user, 'warehouse.item.photo', row.pk, {'asset': str(asset.pk)})
        current = item_data(item_rows(organization, member_technician(membership(request.user))).get(pk=row.pk))
    return Response(current)


@api_view(['POST'])
@permission_classes([MemberAccess])
@transaction.atomic
def create_qr(request, code):
    if not admin_user(request.user):
        raise PermissionDenied()
    organization = org(request.user)
    Organization.objects.select_for_update(no_key=True).get(pk=organization.pk)
    row = get_object_or_404(item_rows(organization, member_technician(membership(request.user))), code=code)
    if not row.qr_created:
        row.qr_created = True
        row.save(update_fields=['qr_created'])
        audit(request.user, 'warehouse.item.qr.create', row.pk)
    return Response(item_data(row))


@api_view(['GET'])
@permission_classes([MemberAccess])
def print_label(request, code):
    if not admin_user(request.user):
        raise PermissionDenied()
    organization = org(request.user)
    row = get_object_or_404(active_items(organization), code=code, qr_created=True)
    from .warehouse_labels import label_pdf
    response = FileResponse(label_pdf(row, organization.name), content_type='application/pdf',
                            filename=f'QR-{row.code}.pdf')
    response['Cache-Control'] = 'private, no-store'
    return response


def movement_data(row):
    return {
        'id': row.pk, 'kind': row.kind, 'label': row.get_kind_display(), 'item': row.item_id,
        'name': row.item.name, 'article': row.item.article, 'quantity': row.quantity,
        'actor': row.actor_name, 'technician': row.technician.full_name if row.technician_id else None,
        'source_technician': row.source_technician.full_name if row.source_technician_id else None,
        'warehouse_after': row.warehouse_after, 'reserved_after': row.reserved_after,
        'ticket': row.ticket_number, 'request': row.request_number, 'elevator': row.elevator_id,
        'lift': f'{row.elevator.building.address} · {row.elevator.display_number}' if row.elevator_id else None,
        'note': row.note, 'created_at': row.created_at,
    }


@api_view(['GET'])
@permission_classes([MemberAccess])
def movements(request):
    organization = org(request.user)
    rows = WarehouseMovement.objects.filter(item__organization=organization)
    params = request.query_params
    identifier = serializers.IntegerField(min_value=1, max_value=2**63-1)
    if 'ticket' in params:
        ticket = get_object_or_404(Ticket, pk=identifier.run_validation(params['ticket']), organization=organization)
        rows = rows.filter(ticket_number=ticket.pk, kind=K.INSTALL)
    elif 'elevator' in params:
        elevator = get_object_or_404(Elevator, pk=identifier.run_validation(params['elevator']), organization=organization)
        rows = rows.filter(elevator=elevator, kind=K.INSTALL)
    elif not admin_user(request.user):
        technician = member_technician(membership(request.user))
        rows = rows.filter(Q(technician=technician) | Q(source_technician=technician)) if technician else rows.none()
    if 'before' in params:
        rows = rows.filter(pk__lt=identifier.run_validation(params['before']))
    page = list(rows.select_related('item','technician','source_technician','elevator__building')[:51])
    return Response({'results': [movement_data(row) for row in page[:50]],
                     'next': page[49].pk if len(page) == 51 else None})


def add_movement(item, user, kind, quantity, *, technician=None, source_technician=None, elevator=None, ticket=None,
                 part_request=None, note='', token=None, payload=None):
    row = WarehouseMovement.objects.create(
        item=item, actor=user, actor_name=(user.get_full_name() or user.username)[:300],
        kind=kind, quantity=quantity, warehouse_after=item.on_hand, reserved_after=item.reserved,
        technician=technician, source_technician=source_technician, elevator=elevator,
        ticket_number=ticket, request_number=part_request,
        note=note, payload=payload or {}, **({'token': token} if token else {}),
    )
    transaction.on_commit(lambda: logger.info(
        'warehouse movement=%s org=%s item=%s actor=%s kind=%s quantity=%s',
        row.pk, item.organization_id, item.pk, user.pk, kind, quantity))
    return row


def adjust_holding(item, technician, delta):
    holding, _ = WarehouseHolding.objects.get_or_create(item=item, technician=technician)
    quantity = holding.quantity + delta
    if not 0 <= quantity <= LIMIT:
        raise Conflict('Количество выходит за пределы остатка механика.')
    holding.quantity = quantity
    holding.save(update_fields=['quantity'])


def require_available(item, quantity):
    if quantity > item.on_hand - item.reserved:
        raise Conflict('Недостаточно свободного остатка на складе.')


def installation_lift(user, organization, data):
    ticket = get_object_or_404(Ticket.objects.select_for_update(), organization=organization, pk=data['ticket'])
    if ticket.priority == Ticket.Priority.ENTRAPMENT or not can_complete_ticket(user, ticket):
        raise PermissionDenied('Установку может записать исполнитель или дежурный по открытой заявке.')
    elevator_id = data['elevator']
    if elevator_id not in (ticket.elevator_id, ticket.second_elevator_id):
        if not ticket.extra_elevators.filter(pk=elevator_id).exists():
            raise ValidationError('Выберите лифт из этой заявки.')
    return get_object_or_404(Elevator, organization=organization, pk=elevator_id, deleted_at__isnull=True)


def reserve_item(item, organization, request_id):
    part = get_object_or_404(PartRequest, pk=request_id, organization=organization)
    if part.status in (PartRequest.Status.ISSUED, PartRequest.Status.CANCELED):
        raise ValidationError('Запрос уже закрыт.')
    if WarehouseReservation.objects.filter(request=part).exists():
        raise Conflict('На этот запрос уже есть резерв.')
    member = memberships(part.requested_by).filter(organization=organization).first() if part.requested_by_id else None
    technician = member_technician(member)
    if not technician:
        raise ValidationError('У автора запроса нет действующей карточки механика в этой организации.')
    require_available(item, part.quantity)
    item.reserved += part.quantity
    return WarehouseReservation.objects.create(item=item, request=part, technician=technician, quantity=part.quantity)


def release_canceled_reservation(user, part):
    # The part update and stock movements lock the same organization row.
    row = WarehouseReservation.objects.select_related('item').filter(request=part).first()
    if row:
        item = row.item
        item.reserved -= row.quantity
        item.revision += 1
        item.save(update_fields=['reserved','revision'])
        add_movement(item, user, K.RELEASE, row.quantity, technician=row.technician,
                     part_request=part.pk, note='Запрос отменён')
        row.delete()


def complete_reservation(user, row):
    part = row.request
    previous = part.status
    part.status = PartRequest.Status.ISSUED
    part.save(update_fields=['status', 'updated_at'])
    event = audit(user, 'part.edit', part.pk, {'before': {'status': previous}, 'after': {'status': part.status}})
    from .notification_inbox import enqueue_part
    enqueue_part(part, event, created=False)


def apply_operation(user, organization, item, data, token):
    kind = data['kind']
    quantity = data.get('quantity', 0)
    technician = member_technician(membership(user))
    elevator = source_technician = None
    if kind in (K.TAKE, K.RETURN, K.TRANSFER, K.INSTALL) and not technician:
        raise PermissionDenied('Для операции нужна действующая карточка механика.')
    if kind in (K.ISSUE, K.COUNT, K.RESERVE, K.RELEASE, K.CLAIM) and not admin_user(user):
        raise PermissionDenied()
    if kind == K.RECEIVE:
        item.on_hand += quantity
    elif kind in (K.TAKE, K.ISSUE):
        require_available(item, quantity)
        if kind == K.ISSUE:
            people = Technician.objects.filter(organization=organization, active=True).filter(
                Q(role=Technician.Role.MECHANIC) | Q(membership__role='MECHANIC', membership__active=True))
            technician = get_object_or_404(people, pk=data['technician'])
        adjust_holding(item, technician, quantity)
        item.on_hand -= quantity
    elif kind == K.RETURN:
        adjust_holding(item, technician, -quantity)
        item.on_hand += quantity
    elif kind == K.TRANSFER:
        source_technician = technician
        technician = get_object_or_404(transfer_targets(organization, source_technician), pk=data['technician'])
        adjust_holding(item, source_technician, -quantity)
        adjust_holding(item, technician, quantity)
    elif kind == K.INSTALL:
        elevator = installation_lift(user, organization, data)
        adjust_holding(item, technician, -quantity)
    elif kind == K.COUNT:
        if item.revision != data['revision']:
            raise Conflict()
        if quantity < item.reserved:
            raise Conflict('Фактический остаток ниже резерва. Сначала пересмотрите резервы.')
        quantity, item.on_hand = quantity-item.on_hand, quantity
    elif kind == K.RESERVE:
        row = reserve_item(item, organization, data['request'])
        quantity, technician = row.quantity, row.technician
    else:
        row = get_object_or_404(WarehouseReservation.objects.select_related('request', 'technician'),
                                item=item, request_id=data['request'])
        quantity = row.quantity
        if kind == K.CLAIM:
            if not row.technician.active or row.technician.organization_id != organization.pk:
                raise Conflict('Карточка получателя архивирована.')
            adjust_holding(item, row.technician, quantity)
            item.on_hand -= quantity
            complete_reservation(user, row)
        technician = row.technician
        item.reserved -= quantity
        row.delete()
    if item.on_hand > LIMIT:
        raise Conflict('Превышен допустимый остаток на складе.')
    item.revision += 1
    item.save(update_fields=['on_hand','reserved','revision'])
    return add_movement(item, user, kind, quantity, technician=technician, source_technician=source_technician,
                        elevator=elevator,
                        ticket=data.get('ticket'), part_request=data.get('request'),
                        note=data.get('note',''), token=token, payload=data)


@api_view(['POST'])
@permission_classes([MemberAccess])
def operate(request, code):
    organization = org(request.user)
    form = MovementForm(data=request.data)
    form.is_valid(raise_exception=True)
    options = dict(form.validated_data)
    token = options.pop('token')
    try:
        with transaction.atomic():
            Organization.objects.select_for_update(no_key=True).get(pk=organization.pk)
            item = get_object_or_404(active_items(organization), code=code)
            # The organization lock also serializes membership updates.
            # Recheck the right before applying or replaying a receipt.
            if options['kind'] == K.RECEIVE and not can_receive(request.user, organization.pk):
                raise PermissionDenied()
            row = item.movements.filter(token=token).first()
            if row:
                if row.actor_id != request.user.pk or row.payload != options:
                    raise Conflict('Идентификатор уже использован для другой операции.')
            else:
                row = apply_operation(request.user, organization, item, options, token)
            current = item_rows(organization, member_technician(membership(request.user))).get(pk=item.pk)
    except APIException as error:
        logger.info('warehouse rejected org=%s actor=%s kind=%s status=%s',
                    organization.pk, request.user.pk, options['kind'], error.status_code)
        raise
    return Response({'movement': movement_data(row), 'item': item_data(current)})
