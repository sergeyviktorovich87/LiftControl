import csv
import io
import warnings
from datetime import datetime, timedelta, time
from zoneinfo import ZoneInfo
from django.contrib.auth import logout
from django.core.files.base import ContentFile
from django.db import IntegrityError, transaction
from django.db.models import OuterRef, Prefetch, Subquery, Exists
from django.http import FileResponse, HttpResponse
from django.middleware.csrf import get_token
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.views.decorators.cache import never_cache
from PIL import Image, ImageOps, UnidentifiedImageError
from rest_framework import mixins
from rest_framework.decorators import api_view, permission_classes, action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.viewsets import ModelViewSet, GenericViewSet
from rest_framework.throttling import UserRateThrottle
from .models import Building, Elevator, Maintenance, Technician, Ticket, Organization, DutyShift, PartRequest, PartPhoto, ChatMessage, Document, TicketPhoto, AuditEvent, DutySwap, ChatAttachment, DocumentRevision, TicketEvent, TicketDeliveryReceipt
from .uploads import MAX_FILE_BYTES, MAX_FILE_MB, MAX_MULTIPART_FILES
from .serializers import BuildingSerializer, ElevatorSerializer, MaintenanceSerializer, TechnicianSerializer, TicketSerializer, DutySerializer, PartSerializer, ChatSerializer, DocumentSerializer
from .access import MemberAccess, ManagerWrite, org, role, manager, admin_user, technician_id, audit, commissioning_access
from .repair_state import repair_events
from .scheduling import preview_plan, apply_plan
from .updates import VERSION
from .pwa_icons import organization_icon_url


@api_view(['GET'])
@permission_classes([AllowAny])
def health(request):
    return Response({'status':'ok','service':'LiftControl API','version':VERSION,'android_api':1,'field_ops_api':1,'offline_sync_api':1,
                     'capabilities':['lift-stop','native-push','updates','staff-management','personal-tasks','chat-media','entrapment','document-edit','offline-sync','document-delete','media-vault','commissioning','notification-inbox','maintenance-pdf']})


@never_cache
@api_view(['GET'])
@permission_classes([MemberAccess])
def me(request):
    organization = org(request.user)
    from .organizations import available_organizations
    from .avatars import own_avatar_url, technician_avatar_url
    from .appearance_defaults import organization_preferences
    appearance = {'appearance_defaults_api': 1, 'appearance_defaults': organization_preferences(organization.pk)}
    avatar = own_avatar_url(request.user, organization)
    pwa_icon = organization_icon_url(organization.name, 192)
    is_adjuster = role(request.user) == 'ADJUSTER'
    has_commissioning = commissioning_access(request.user)
    from .private_chat import eligible_people, OPERATIONS, COMMISSIONING
    private_chat_enabled = eligible_people(organization.pk, COMMISSIONING if is_adjuster else OPERATIONS).filter(user_id=request.user.pk).exists()
    if is_adjuster:
        return Response({
            **appearance,
            'id': request.user.pk, 'name': request.user.get_full_name() or request.user.username,
            'avatar_api': 1, 'avatar_url': avatar, 'pwa_icon_url': pwa_icon,
            'role': 'ADJUSTER', 'organization': organization.name, 'organization_id': organization.pk,
            'organizations': available_organizations(request.user), 'commissioning_only': True,
            'can_commissioning': has_commissioning, 'can_manage': False,
            'can_manage_access': False, 'can_create_ticket': False,
            'can_access_warehouse':False, 'can_access_documentation':False, 'vacation_api':1,
            'field_ops_api': 0, 'offline_sync_api': 0, 'media_api': 0, 'self_push_api': 1,
            'commissioning_sync_api': 1,
            'notification_live_api':1, 'notification_counts_api': 1, 'private_chat_api': int(private_chat_enabled), 'presence_api':1,
            'nameplates_api': 1, 'home_condition_api': 0, 'message_receipts_api': 1, 'notification_content_api': 1, 'notification_push_read_api': 1, 'commissioning_notification_tabs': 1,
            'timezone': organization.timezone, 'utc_offset_minutes': int(timezone.now().astimezone(ZoneInfo(organization.timezone)).utcoffset().total_seconds()//60), 'server_time': timezone.now(),
            'csrf': get_token(request),
        })
    from .ticket_flow import is_on_duty, can_create_ticket
    from .duty_flow import current_shift, early_shift, shift_data
    from .organizations import available_organizations
    from .mobile_sync import offline_grant
    from .duty_routing import available, decision
    shift = current_shift(request.user)
    duty = shift_data(shift)
    if duty is not None:
        duty['avatar_url'] = technician_avatar_url(organization, shift.technician_id)
        from .mechanics import duty_monthly_ticket_leader
        duty['monthly_ticket_leader'] = duty_monthly_ticket_leader(organization, shift.technician_id, timezone.now())
    route = decision(organization, shift, timezone.now())
    incoming = early_shift(organization, timezone.now(), shift)[1] if shift and role(request.user) == 'MECHANIC' else None
    if incoming and incoming.technician_id != technician_id(request.user):
        incoming = None
    return Response({**appearance, 'avatar_api': 1, 'avatar_url': avatar, 'pwa_icon_url': pwa_icon, 'staff_directory_api': 1,
        'commissioning_only':False, 'can_commissioning':has_commissioning, 'commissioning_sync_api':1,
        'private_chat_api': int(private_chat_enabled), 'presence_api':1,
        'notification_live_api':1, 'notification_counts_api':1, 'notification_push_read_api':1, 'lift_documents_api':1, 'commissioning_notification_tabs':1,
        'chat_design_api':1, 'nameplates_api':1, 'home_condition_api':1, 'monthly_lift_tickets_api':1, 'message_receipts_api':1, 'notification_content_api':1, 'ticket_delivery_api':1, 'duty_analytics_api':1, 'mechanics_api':1, 'warehouse_api':1, 'can_manage_part_requests':admin_user(request.user),
        'can_manage_lift_documents': admin_user(request.user),
        'can_access_warehouse':role(request.user) != 'DISPATCHER',
        'can_access_documentation':role(request.user) != 'DISPATCHER',
        'home_feed_api':1, 'ticket_history_api':1, 'can_configure_home':admin_user(request.user),
        'media_api':1,'offline_sync_api':1,'self_push_api':1, 'offline_grant':offline_grant(request.user),
        'on_duty':is_on_duty(request.user),'can_create_ticket':can_create_ticket(request.user),
        'id':request.user.id,'name':request.user.get_full_name() or request.user.username,'role':role(request.user),'field_ops_api':1,
        'organization':organization.name,'organization_id':organization.pk,'organizations':available_organizations(request.user),
        'timezone':organization.timezone,'utc_offset_minutes':int(timezone.now().astimezone(ZoneInfo(organization.timezone)).utcoffset().total_seconds()//60),
        'server_time':timezone.now(),'duty_start':organization.duty_start.strftime('%H:%M'),
        'duty_shift':duty, 'early_duty_shift':shift_data(incoming), 'ticket_routing':{'reason':route, 'available':route != 'lift' and available(organization,shift)}, 'duty_roster_api': 1, 'duty_roster_review_api': 1, 'duty_planner_api':1, 'vacation_api':1,
        'duty_assignment_api':1, 'next_duty_shift':shift_data(DutyShift.objects.filter(organization=organization,start__gt=timezone.now()).select_related('technician').order_by('start').first()), 'technician':technician_id(request.user),
        'can_manage_access':role(request.user) in ('ADMIN','DIRECTOR'),
        'can_manage':manager(request.user),'can_export_chat':admin_user(request.user),'chat_sync_api':1,'is_superuser':request.user.is_superuser,
        'csrf':get_token(request)})


@api_view(['POST'])
@permission_classes([MemberAccess])
def sign_out(request):
    # Logging out from a shared phone must revoke its background push capability.
    endpoint = request.data.get('push_endpoint', '')
    from .push_notifications import valid_endpoint
    if isinstance(endpoint, str) and valid_endpoint(endpoint):
        request.user.push_subscriptions.filter(endpoint=endpoint).delete()
    logout(request)
    return Response({'ok':True})


@api_view(['GET'])
@permission_classes([MemberAccess])
def dashboard(request):
    organization = org(request.user)
    today = timezone.localdate()
    return Response({'buildings':Building.objects.filter(organization=organization,deleted_at__isnull=True).count(),
        'elevators':Elevator.objects.filter(organization=organization,active=True).count(),
        'technicians':Technician.objects.filter(organization=organization,active=True).count(),
        'open_tickets':Ticket.objects.filter(organization=organization).exclude(status__in=['DONE','CANCELED']).count(),
        'maintenance_today':Maintenance.objects.filter(organization=organization,planned_date=today).count()})


class TenantViewSet(ModelViewSet):
    permission_classes = [ManagerWrite]
    http_method_names = ['get','post','patch','head','options']
    def get_queryset(self):
        return super().get_queryset().filter(organization=org(self.request.user))
    def perform_create(self,serializer):
        obj = serializer.save(organization=org(self.request.user))
        audit(self.request.user, self.basename+'.create', obj.pk)
    def perform_update(self,serializer):
        obj = serializer.save()
        audit(self.request.user, self.basename+'.update', obj.pk)


class BuildingViewSet(TenantViewSet):
    queryset = Building.objects.all()
    serializer_class = BuildingSerializer

    http_method_names = ['get', 'post', 'patch', 'delete', 'head', 'options']

    def get_queryset(self):
        rows=super().get_queryset()
        return rows if self.action=='retrieve' else rows.filter(deleted_at__isnull=True)

    @transaction.atomic
    def perform_update(self,serializer):
        serializer.instance=get_object_or_404(self.get_queryset().select_for_update(),pk=serializer.instance.pk,deleted_at__isnull=True)
        super().perform_update(serializer)

    def destroy(self, request, *args, **kwargs):
        from .object_deletion import delete_building
        self.get_object()
        delete_building(request.user,kwargs['pk'],request.data)
        return Response(status=204)



class TechnicianViewSet(TenantViewSet):
    def get_permissions(self):
        from .access import OwnerWrite
        return [OwnerWrite()]
    queryset = Technician.objects.all()
    serializer_class = TechnicianSerializer

    @action(detail=True, methods=['post'])
    def archive(self, request, pk=None):
        from .archiving import archive_technician
        self.get_object()
        archive_technician(request.user, pk, request.data)
        return Response({'ok': True})


class ElevatorViewSet(TenantViewSet):
    queryset = Elevator.objects.select_related('building','assigned_technician').all()
    serializer_class = ElevatorSerializer

    http_method_names = ['get','post','patch','delete','head','options']

    def get_queryset(self):
        rows=super().get_queryset()
        return rows if self.action in ('retrieve','documents') else rows.filter(deleted_at__isnull=True,building__deleted_at__isnull=True)

    @transaction.atomic
    def perform_create(self,serializer):
        get_object_or_404(Building.objects.select_for_update(),pk=serializer.validated_data['building'].pk,organization=org(self.request.user),deleted_at__isnull=True)
        super().perform_create(serializer)

    @transaction.atomic
    def perform_update(self,serializer):
        parent=serializer.validated_data.get('building',serializer.instance.building)
        get_object_or_404(Building.objects.select_for_update(),pk=parent.pk,organization=org(self.request.user),deleted_at__isnull=True)
        serializer.instance=get_object_or_404(self.get_queryset().select_for_update(of=('self',)),pk=serializer.instance.pk,deleted_at__isnull=True)
        super().perform_update(serializer)

    def destroy(self,request,*args,**kwargs):
        from .object_deletion import delete_elevator
        self.get_object()
        delete_elevator(request.user,kwargs['pk'],request.data)
        return Response(status=204)

    @action(detail=True, methods=['post'])
    def archive(self, request, pk=None):
        from .archiving import archive_elevator
        self.get_object()
        archive_elevator(request.user, pk, request.data)
        return Response({'ok': True})
    @action(detail=True,methods=['get'])
    def documents(self,request,pk=None):
        elevator = self.get_object()
        from .documentation import matches_elevator
        docs = Document.objects.filter(organization=elevator.organization, deleted_at__isnull=True).select_related('folder__parent__parent')
        docs = [doc for doc in docs if matches_elevator(doc, elevator)]
        return Response(DocumentSerializer(docs,many=True).data)


class TicketViewSet(TenantViewSet):
    permission_classes = [MemberAccess]
    queryset = Ticket.objects.select_related(
        'building', 'elevator__building', 'elevator__assigned_technician', 'second_elevator', 'assigned_to', 'created_by'
    ).annotate(has_repair_decision=Exists(repair_events().filter(ticket_id=OuterRef('pk'),organization_id=OuterRef('organization_id'))),last_dispatch=Subquery(TicketEvent.objects.filter(
        ticket_id=OuterRef('pk'), action__in=('created', 'reassigned', 'escalated'),
    ).order_by('-pk').values('pk')[:1])).prefetch_related(
        'extra_elevators',
        Prefetch('delivery_receipts',
                 queryset=TicketDeliveryReceipt.objects.select_related('event').order_by('-event_id', 'pk'),
                 to_attr='recent_delivery'),
        Prefetch('photos', queryset=TicketPhoto.objects.filter(deleted_at__isnull=True).select_related('uploaded_by'),
                 to_attr='current_photos')
    )
    serializer_class = TicketSerializer
    http_method_names = ['get', 'post', 'patch', 'delete', 'head', 'options']

    def list(self, request, *args, **kwargs):
        from .access import ticket_list_membership_snapshot
        with ticket_list_membership_snapshot(request.user):
            return super().list(request, *args, **kwargs)

    def retrieve(self, request, *args, **kwargs):
        from .avatars import technician_avatar_url
        ticket = self.get_object()
        data = self.get_serializer(ticket).data
        data['assignee_avatar_url'] = (
            technician_avatar_url(ticket.organization, ticket.assigned_to_id) if ticket.assigned_to_id else None
        )
        return Response(data)

    def create(self, request, *args, **kwargs):
        from .ticket_flow import create_ticket
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        # The server validates assignment; author and status remain server controlled.
        allowed = {k: v for k, v in serializer.validated_data.items()
                   if k in ('building', 'elevator', 'second_elevator', 'extra_elevators', 'title', 'description', 'priority', 'assigned_to', 'entrance_hint', 'floor_hint', 'contact_name', 'contact_phone')}
        ticket = create_ticket(request.user, allowed)
        return Response(self.get_serializer(ticket).data, status=201)

    @transaction.atomic
    def partial_update(self, request, *args, **kwargs):
        from .ticket_flow import PRIVILEGED
        if role(request.user) not in PRIVILEGED:
            raise PermissionDenied('Изменить исходные сведения может только диспетчер или руководитель.')
        from django.shortcuts import get_object_or_404
        company = org(request.user)
        if getattr(request.data, 'get', lambda key: None)('priority') == Ticket.Priority.ENTRAPMENT:
            from .duty_flow import lock_duty_boundary
            lock_duty_boundary(company.pk)
        ticket = get_object_or_404(Ticket.objects.select_for_update(), pk=kwargs['pk'], organization=company)
        if ticket.status != Ticket.Status.NEW:
            raise ValidationError('Исходные сведения меняются только до принятия заявки.')
        allowed = ('title', 'description', 'priority')
        if not request.data or any(k not in allowed for k in request.data.keys()):
            raise ValidationError('Разрешено менять только название, описание и приоритет заявки.')
        serializer = self.get_serializer(ticket, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        previous_priority = ticket.priority
        if previous_priority==Ticket.Priority.ENTRAPMENT and serializer.validated_data.get('priority',previous_priority)!=previous_priority:
            raise ValidationError('Используйте изменение типа с подтверждением освобождения людей.')
        serializer.save()
        from .ticket_flow import add_event
        fields = ', '.join(sorted(request.data.keys()))
        add_event(ticket, request.user, 'corrected', before=ticket.status,
                  after=ticket.status, reason='Изменены поля: ' + fields)
        if previous_priority != Ticket.Priority.ENTRAPMENT and ticket.priority == Ticket.Priority.ENTRAPMENT:
            add_event(ticket, request.user, 'escalated', before=ticket.status, after=ticket.status)
        return Response(serializer.data)

    def update(self, request, *args, **kwargs):
        raise PermissionDenied('Используйте предусмотренные операции заявки.')

    def destroy(self, request, *args, **kwargs):
        raise PermissionDenied('Заявки не удаляются. Дежурный может отменить заявку с причиной.')

    @action(detail=True, methods=['post'], url_path='correct')
    @transaction.atomic
    def correct(self, request, pk=None):
        from django.shortcuts import get_object_or_404
        from django.utils.dateparse import parse_datetime
        from .ticket_flow import can_correct_ticket
        from .ticket_corrections import LABELS, apply_correction
        company = org(request.user)
        if getattr(request.data, 'get', lambda key: None)('priority') == Ticket.Priority.ENTRAPMENT:
            from .duty_flow import lock_duty_boundary
            lock_duty_boundary(company.pk)
        ticket = get_object_or_404(Ticket.objects.select_for_update(), pk=pk, organization=company)
        if not can_correct_ticket(request.user, ticket):
            raise PermissionDenied('Нет права исправлять эту заявку.')
        allowed = LABELS.keys()
        if not request.data or set(request.data) - allowed - {'reason', 'expected_updated_at', 'people_released'}:
            raise ValidationError('Переданы поля, недоступные для исправления.')
        reason = request.data.get('reason', '')
        if not isinstance(reason, str) or not 5 <= len(reason.strip()) <= 500:
            raise ValidationError('Укажите причину исправления: от 5 до 500 символов.')
        stamp = request.data.get('expected_updated_at')
        try:
            expected = parse_datetime(stamp) if isinstance(stamp, str) else None
        except ValueError:
            expected = None
        if expected is None or expected != ticket.updated_at:
            return Response({'detail':'Заявка уже изменилась. Обновите карточку и повторите исправление.'}, status=409)
        values = {k:v for k,v in request.data.items() if k in allowed}
        if not values:
            raise ValidationError('Нет полей для исправления.')
        if 'building' in values and str(values['building']) != str(ticket.building_id):
            values.setdefault('elevator', None)
            values.setdefault('second_elevator', None)
            values.setdefault('extra_elevators', [])
        serializer = self.get_serializer(ticket, data=values, partial=True)
        serializer.is_valid(raise_exception=True)
        ticket = apply_correction(request.user, ticket, serializer, set(values), reason.strip(),
                                  request.data.get('people_released'))
        return Response(self.get_serializer(ticket).data)

    @action(detail=True, methods=['post'], url_path='change-type')
    def change_type(self,request,pk=None):
        from .ticket_flow import change_ticket_type
        self.get_object()
        return Response(self.get_serializer(change_ticket_type(request.user,pk,request.data.get('priority'),request.data.get('reason'),request.data.get('people_released'), expected_updated_at=request.data.get('expected_updated_at'))).data)

    @action(detail=True, methods=['post'], url_path='identify-lift')
    def identify_lift(self, request, pk=None):
        from .ticket_flow import identify_lift
        self.get_object()
        return Response(self.get_serializer(identify_lift(request.user, pk, request.data.get('elevator'))).data)

    @action(detail=True, methods=['post'], url_path='mark-repair')
    @transaction.atomic
    def mark_repair(self,request,pk=None):
        from .repair_state import can_mark_repair, in_repair
        from .ticket_flow import add_event, PRIVILEGED, is_on_duty, can_finish_ticket, repair_assignee, change_assignee
        ticket=get_object_or_404(Ticket.objects.select_for_update(),pk=pk,organization=org(request.user))
        if ticket.priority == Ticket.Priority.ENTRAPMENT:
            raise ValidationError('Сначала освободите людей и подтвердите это в действии для застревания.')
        if not (can_finish_ticket(request.user,ticket) or role(request.user) in PRIVILEGED or is_on_duty(request.user)):
            raise PermissionDenied('Передать заявку в ремонт может исполнитель, дежурный или диспетчер.')
        assigned_to = request.data.get('assigned_to')
        if in_repair(ticket):
            if repair_assignee(request.user, ticket, assigned_to):
                raise ValidationError({'assigned_to': 'Заявка уже передана в ремонт. Обновите карточку.'})
            return Response(self.get_serializer(ticket).data)
        if not can_mark_repair(request.user,ticket):
            raise ValidationError('Выберите лифт в открытой заявке перед передачей в ремонт.')
        reason=request.data.get('reason','')
        if not isinstance(reason,str) or not 5 <= len(reason.strip()) <= 1000:
            raise ValidationError('Опишите требуемый ремонт: от 5 до 1000 символов.')
        assignee = repair_assignee(request.user, ticket, assigned_to)
        ticket.save(update_fields=['updated_at'])
        add_event(ticket,request.user,'repair_requested',before=ticket.status,after=ticket.status,reason=reason.strip())
        if assignee:
            change_assignee(ticket, assignee, request.user, reason.strip())
        return Response(self.get_serializer(ticket).data)

    @action(detail=True, methods=['post'], url_path='transfer-to-repair')
    def transfer_to_repair(self, request, pk=None):
        from .ticket_flow import transfer_to_repair
        self.get_object()
        ticket = transfer_to_repair(request.user, pk, request.data.get('description', ''),
                                    request.data.get('people_released'), request.data.get('assigned_to'),
                                    expected_updated_at=request.data.get('expected_updated_at'))
        return Response(self.get_serializer(ticket).data)

    @action(detail=True, methods=['post'])
    def accept(self, request, pk=None):
        from .ticket_flow import accept_ticket
        self.get_object()
        return Response(self.get_serializer(accept_ticket(request.user, pk, push_context=request.data.get('push_context'))).data)

    @action(detail=True, methods=['post'], url_path='acknowledge-entrapment')
    def acknowledge_entrapment(self, request, pk=None):
        from .ticket_flow import acknowledge_entrapment
        self.get_object()
        return Response(self.get_serializer(acknowledge_entrapment(request.user, pk, push_context=request.data.get('push_context'),
            expected_updated_at=request.data.get('expected_updated_at'))).data)

    @action(detail=True, methods=['post'])
    def complete(self, request, pk=None):
        from .ticket_flow import complete_ticket
        self.get_object()
        return Response(self.get_serializer(
            complete_ticket(request.user, pk, request.data.get('work_description', ''), request.data.get('people_released'),
                            expected_updated_at=request.data.get('expected_updated_at'))
        ).data)

    @action(detail=True, methods=['post'])
    def stop(self, request, pk=None):
        from .ticket_flow import stop_ticket
        self.get_object()
        return Response(self.get_serializer(stop_ticket(request.user, pk, request.data.get('reason'))).data)

    @action(detail=True, methods=['post'])
    def resume(self, request, pk=None):
        from .ticket_flow import resume_ticket
        self.get_object()
        return Response(self.get_serializer(resume_ticket(request.user, pk)).data)

    @action(detail=True, methods=['post'], url_path='long-repair')
    def long_repair(self, request, pk=None):
        from .ticket_flow import defer_repair
        self.get_object()
        ticket = defer_repair(request.user, pk, request.data.get('reason'), request.data.get('expected_date'))
        return Response(self.get_serializer(ticket).data)

    @action(detail=True, methods=['post'])
    def cancel(self, request, pk=None):
        from .ticket_flow import cancel_ticket
        self.get_object()
        return Response(self.get_serializer(
            cancel_ticket(request.user, pk, request.data.get('reason', ''), request.data.get('outcome'),
                          expected_updated_at=request.data.get('expected_updated_at'))
        ).data)

    @action(detail=True, methods=['post'])
    def assign(self, request, pk=None):
        from .ticket_flow import reassign_ticket
        self.get_object()
        return Response(self.get_serializer(
            reassign_ticket(request.user, pk, request.data.get('assigned_to'),
                            request.data.get('reason', ''))
        ).data)

    @action(detail=True, methods=['post'])
    def comment(self, request, pk=None):
        from .ticket_flow import add_comment
        self.get_object()
        note = add_comment(request.user, pk, request.data.get('body', ''))
        return Response({'id': note.pk, 'created_at': note.created_at, 'body': note.body}, status=201)

    @action(detail=True, methods=['get'])
    def history(self, request, pk=None):
        ticket = self.get_object()
        from .message_receipts import summaries
        receipts = summaries(ticket.organization_id, 'ticket_comment', ticket.comments.values_list('pk', flat=True))
        return Response({
            'events': [
                {'id': e.pk, 'action': e.action, 'before': e.before, 'after': e.after,
                 'reason': e.reason, 'created_at': e.created_at,
                 'actor': (e.actor.get_full_name() or e.actor.username) if e.actor else 'Система'}
                for e in ticket.events.select_related('actor')
            ],
            'comments': [
                {'id': c.pk, 'body': c.body, 'kind': c.kind, 'created_at': c.created_at,
                 'author_id': c.author_id, 'receipt': receipts.get(c.pk, {'total': 0, 'delivered': 0, 'read': 0}) if c.author_id == request.user.pk else None,
                 'author': (c.author.get_full_name() or c.author.username) if c.author else 'Система'}
                for c in ticket.comments.select_related('author')
            ],
        })

    @action(detail=True, methods=['post'])
    def photos(self, request, pk=None):
        ticket = self.get_object()
        from .ticket_photos import save_photo
        photo = save_photo(request.user, ticket, request.FILES.get('file'),
            expected_updated_at=request.data.get('expected_updated_at'))
        return Response({'id': photo.pk, 'url': f'/api/tickets/{ticket.pk}/photos/{photo.pk}/'}, status=201)

    @action(detail=True, methods=['get', 'delete'], url_path=r'photos/(?P<photo_id>\d+)')
    def photo(self, request, pk=None, photo_id=None):
        ticket = self.get_object()
        from django.shortcuts import get_object_or_404
        photo = get_object_or_404(ticket.photos, pk=photo_id, deleted_at__isnull=True)
        if request.method == 'DELETE':
            raise PermissionDenied('Фотографии являются частью истории заявки и не удаляются.')
        if photo.asset_id:
            from .media import serve
            return serve(photo.asset,request)
        response = FileResponse(photo.file.open('rb'), content_type='image/jpeg')
        response['Cache-Control'] = 'private, no-store'
        response['X-Content-Type-Options'] = 'nosniff'
        return response


class MaintenanceViewSet(TenantViewSet):
    permission_classes = [MemberAccess]
    queryset = Maintenance.objects.select_related('elevator__building','technician').all()
    serializer_class = MaintenanceSerializer


class DutyViewSet(TenantViewSet):
    queryset = DutyShift.objects.select_related('technician').all()
    serializer_class = DutySerializer
    http_method_names = ['get','post','patch','delete','head','options']
    permission_classes = [MemberAccess]
    def get_permissions(self):
        if self.action in ('list','retrieve','acknowledge','swap'):
            return [MemberAccess()]
        return [ManagerWrite()]
    def get_queryset(self):
        q = super().get_queryset()
        start,end = self.request.query_params.get('from'),self.request.query_params.get('to')
        if start and end:
            try:
                tz = ZoneInfo(org(self.request.user).timezone)
                a = datetime.combine(datetime.strptime(start,'%Y-%m-%d').date(),time.min,tzinfo=tz)
                b = datetime.combine(datetime.strptime(end,'%Y-%m-%d').date()+timedelta(days=1),time.min,tzinfo=tz)
                if not 0 < (b-a).days <= 366:
                    raise ValueError()
                q = q.filter(start__lt=b,end__gt=a)
            except ValueError:
                raise ValidationError('Неверный период; максимум 366 дней.')
        return q
    @transaction.atomic
    def create(self,request,*args,**kwargs):
        Organization.objects.select_for_update().get(pk=org(request.user).pk)
        return super().create(request,*args,**kwargs)
    def perform_create(self, serializer):
        if serializer.validated_data['start'] <= timezone.now():
            raise ValidationError('Назначение возможно только для будущих смен.')
        super().perform_create(serializer)
    @transaction.atomic
    def update(self,request,*args,**kwargs):
        Organization.objects.select_for_update().get(pk=org(request.user).pk)
        shift = self.get_object()
        if shift.start <= timezone.now():
            raise ValidationError('Начавшуюся смену передают через запрос подмены.')
        if shift.swaps.filter(status='PENDING').exists():
            raise ValidationError('Есть ожидающая подтверждения подмена. Сначала отмените запрос подмены.')
        return super().update(request,*args,**kwargs)
    def perform_update(self,serializer):
        shift = serializer.instance
        before = {'technician':shift.technician_id,'start':shift.start.isoformat(),
                  'end':shift.end.isoformat(),'kind':shift.kind,'assignment_mode':shift.assignment_mode}
        updated = serializer.save(roster_generated=False)
        after = {'technician':updated.technician_id,'start':updated.start.isoformat(),
                 'end':updated.end.isoformat(),'kind':updated.kind,'assignment_mode':updated.assignment_mode}
        if before != after:
            audit(self.request.user,'duty.edit',updated.pk,{'before':before,'after':after})
    @transaction.atomic
    def destroy(self,request,*args,**kwargs):
        Organization.objects.select_for_update().get(pk=org(request.user).pk)
        shift = self.get_object()
        if shift.start <= timezone.now():
            raise ValidationError('Начавшиеся и завершённые смены сохраняются в истории.')
        if shift.swaps.exists():
            raise ValidationError('Смена содержит историю запросов подмены. Измените назначение без удаления.')
        audit(request.user,'duty.remove',shift.pk)
        shift.delete()
        return Response(status=204)
    @action(detail=True,methods=['post'],url_path='assignment')
    @transaction.atomic
    def assignment(self,request,pk=None):
        from django.utils.dateparse import parse_datetime
        from .duty_flow import shift_data
        from .ticket_flow import eligible_assignee
        Organization.objects.select_for_update().get(pk=org(request.user).pk)
        shift=get_object_or_404(DutyShift.objects.select_for_update(),pk=pk,organization=org(request.user))
        if shift.end <= timezone.now():
            raise ValidationError('Завершённую смену нельзя изменять.')
        if set(request.data) != {'assignment_mode','expected_updated_at'}:
            raise ValidationError('Укажите режим распределения и версию смены.')
        mode=request.data.get('assignment_mode')
        if mode not in DutyShift.AssignmentMode.values:
            raise ValidationError('Выберите режим распределения заявок.')
        try:
            stamp=parse_datetime(request.data['expected_updated_at'])
        except (ValueError,TypeError):
            stamp=None
        if stamp != shift.updated_at:
            return Response({'detail':'Смена изменилась. Обновите график и повторите настройку.'},status=409)
        if mode == DutyShift.AssignmentMode.DUTY:
            eligible_assignee(request.user,shift.technician_id)
        if mode != shift.assignment_mode:
            before=shift.assignment_mode
            before_stamp=shift.updated_at
            shift.assignment_mode=mode
            shift.save(update_fields=['assignment_mode','updated_at'])
            # Only routing changed; an already pending handover remains valid.
            shift.swaps.filter(status='PENDING').update(shift_version=shift.updated_at)
            audit(request.user,'duty.assignment',shift.pk,{
                'before':before,'after':mode,
                'before_updated_at':before_stamp.isoformat(),
                'after_updated_at':shift.updated_at.isoformat(),
                'shift_identity':[shift.technician_id,shift.start.isoformat(),shift.end.isoformat()],
            })
        return Response(shift_data(shift))

    @action(detail=True,methods=['post'])
    def acknowledge(self,request,pk=None):
        from .duty_flow import acknowledge
        self.get_object()
        early = request.data.get('early', False) if hasattr(request.data, 'get') else False
        context = request.data.get("push_context") if hasattr(request.data, "get") else None
        return Response(acknowledge(request.user,pk, early=early, push_context=context))
    @action(detail=True,methods=['post'])
    def swap(self,request,pk=None):
        from .duty_flow import request_swap, swap_data
        self.get_object()
        return Response(swap_data(request_swap(request.user,pk,request.data.get('technician'),request.data.get('reason'))),status=201)
    @action(detail=False,methods=['post'])
    def preview(self,request):
        return Response(preview_plan(request.user,request.data))
    @action(detail=False,methods=['post'])
    def apply(self,request):
        return Response(apply_plan(request.user,request.data.get('token','')))


class PartViewSet(TenantViewSet):
    permission_classes = [MemberAccess]
    http_method_names = ['get', 'post', 'patch', 'delete', 'head', 'options']

    def destroy(self, request, *args, **kwargs):
        from rest_framework.exceptions import MethodNotAllowed
        raise MethodNotAllowed('DELETE', detail='Заказы запчастей сохраняются в истории.')
    queryset = PartRequest.objects.select_related('elevator__building', 'requested_by').prefetch_related('photos__asset')
    serializer_class = PartSerializer

    @transaction.atomic
    def update(self, request, *args, **kwargs):
        Organization.objects.select_for_update().get(pk=org(request.user).pk)
        return super().update(request, *args, **kwargs)

    @transaction.atomic
    def perform_create(self, serializer):
        from .notification_inbox import enqueue_part
        part = serializer.save(organization=org(self.request.user), requested_by=self.request.user)
        event = audit(self.request.user, 'part.create', part.pk)
        enqueue_part(part, event, created=True)

    def perform_update(self, serializer):
        before = {k: getattr(serializer.instance, k) for k in ('elevator_id', 'part', 'quantity', 'notes', 'status')}
        part = serializer.save()
        after = {k: getattr(part, k) for k in before}
        if part.status == PartRequest.Status.CANCELED and before['status'] != part.status:
            from .warehouse import release_canceled_reservation
            release_canceled_reservation(self.request.user, part)
        if before != after:
            event = audit(self.request.user, 'part.edit', part.pk, {'before': before, 'after': after})
            if before['status'] != after['status']:
                from .notification_inbox import enqueue_part
                enqueue_part(part, event, created=False)

    @action(detail=True, methods=['post'], url_path='photos')
    def upload_photo(self, request, pk=None):
        from .media_vault import atomic_media, ingest
        part = self.get_object()
        if not (admin_user(request.user) or (part.requested_by_id == request.user.pk and part.status == 'NEW')):
            raise PermissionDenied('Добавить фото может автор новой заявки или администратор.')
        if part.status in ('ORDERED', 'RECEIVED', 'ISSUED'):
            raise ValidationError('После заказа поставщику нельзя менять фотографии заявки.')
        upload = request.FILES.get('file')
        if upload is None or not 0 < upload.size <= MAX_FILE_BYTES:
            raise ValidationError(f'Выберите фото JPEG, PNG или WebP размером до {MAX_FILE_MB} МБ.')
        with atomic_media():
            Organization.objects.select_for_update().get(pk=part.organization_id)
            part.refresh_from_db()
            if part.status in ('ORDERED', 'RECEIVED', 'ISSUED'):
                raise ValidationError('После заказа поставщику нельзя менять фотографии заявки.')
            if not (admin_user(request.user) or (part.requested_by_id == request.user.pk and part.status == 'NEW')):
                raise PermissionDenied('Добавить фото может автор новой заявки или администратор.')
            if part.photos.filter(deleted_at__isnull=True).count() >= 8:
                raise ValidationError('Не более восьми фотографий к заявке.')
            asset = ingest(request.user, upload, video=False)
            photo, created = PartPhoto.objects.get_or_create(
                organization=org(request.user), part=part, asset=asset,
                defaults={'uploaded_by': request.user})
            if photo.deleted_at:
                photo.deleted_at = None
                photo.deleted_by = None
                photo.save(update_fields=['deleted_at', 'deleted_by'])
            if part.status == 'APPROVED':
                part.status = 'NEW'
                part.save(update_fields=['status', 'updated_at'])
                audit(request.user, 'part.approval.invalidate', part.pk, {'source': 'photo'})
            audit(request.user, 'part.photo.add', part.pk, {'photo': photo.pk})
        return Response({'id': photo.pk,
                         'url': f'/api/parts/{part.pk}/photos/{photo.pk}/?organization={part.organization_id}',
                         'content_type': asset.content_type}, status=201 if created else 200)

    @action(detail=True, methods=['get', 'delete'], url_path=r'photos/(?P<photo_id>\d+)')
    def photo(self, request, pk=None, photo_id=None):
        from django.shortcuts import get_object_or_404
        from .media import serve
        part = self.get_object()
        photo = get_object_or_404(PartPhoto.objects.select_related('asset'),
            pk=photo_id, part=part, organization=org(request.user), deleted_at__isnull=True)
        if request.method == 'GET':
            return serve(photo, request)
        if not (admin_user(request.user) or (part.requested_by_id == request.user.pk and part.status == 'NEW')):
            raise PermissionDenied('Удалить фото может автор новой заявки или администратор.')
        if part.status in ('ORDERED', 'RECEIVED', 'ISSUED'):
            raise ValidationError('Фото заказанной запчасти сохраняются в истории.')
        with transaction.atomic():
            Organization.objects.select_for_update().get(pk=part.organization_id)
            part.refresh_from_db()
            if part.status in ('ORDERED', 'RECEIVED', 'ISSUED'):
                raise ValidationError('Фото заказанной запчасти сохраняются в истории.')
            if not (admin_user(request.user) or (part.requested_by_id == request.user.pk and part.status == 'NEW')):
                raise PermissionDenied('Удалить фото может автор новой заявки или администратор.')
            photo.deleted_at = timezone.now()
            photo.deleted_by = request.user
            photo.save(update_fields=['deleted_at', 'deleted_by'])
            if part.status == 'APPROVED':
                part.status = 'NEW'
                part.save(update_fields=['status', 'updated_at'])
                audit(request.user, 'part.approval.invalidate', part.pk, {'source': 'photo'})
            audit(request.user, 'part.photo.remove', part.pk, {'photo': photo.pk})
        return Response(status=204)


class ChatThrottle(UserRateThrottle):
    rate = '30/minute'
    def allow_request(self, request, view):
        return request.method in ('GET','HEAD','OPTIONS') or getattr(view, 'action', None) == 'sync' or super().allow_request(request,view)


class ChatViewSet(mixins.ListModelMixin,mixins.RetrieveModelMixin,mixins.CreateModelMixin,GenericViewSet):
    permission_classes = [MemberAccess]
    queryset = ChatMessage.objects.select_related('author', 'reply_to__author', 'linked_ticket__elevator__building', 'linked_part__elevator__building').prefetch_related('attachments__asset').all()
    serializer_class = ChatSerializer
    throttle_classes = [ChatThrottle]
    def get_queryset(self):
        q = super().get_queryset().filter(organization=org(self.request.user))
        if self.action == 'export':
            start,end = self.request.query_params.get('from'),self.request.query_params.get('to')
            try:
                tz = ZoneInfo(org(self.request.user).timezone)
                a = datetime.combine(datetime.strptime(start,'%Y-%m-%d').date(),time.min,tzinfo=tz)
                b = datetime.combine(datetime.strptime(end,'%Y-%m-%d').date()+timedelta(days=1),time.min,tzinfo=tz)
                if not 0 < (b-a).days <= 366:
                    raise ValueError()
            except (ValueError,TypeError):
                raise ValidationError('Выберите период выгрузки до 366 дней.')
            return q.filter(created_at__gte=a,created_at__lt=b)
        if self.action in ('retrieve', 'pin', 'pinned'):
            return q
        # Newest 200 messages returned oldest-first; bounded UI without leaking other tenants.
        ids = q.order_by('-id').values_list('id',flat=True)[:200]
        return q.filter(id__in=ids).order_by('id')
    @action(detail=False, methods=['post'])
    def sync(self, request):
        from .chat_sync import sync_messages
        company = org(request.user)
        rows = super().get_queryset().filter(organization=company)
        return sync_messages(rows, request.data, lambda page: list(self.get_serializer(page, many=True).data),
                             company_id=company.pk, user_id=request.user.pk)

    @action(detail=False, methods=['get'])
    def pinned(self, request):
        row = self.get_queryset().filter(pinned=True).order_by('-id').first()
        return Response({'message': self.get_serializer(row).data if row else None})

    @action(detail=True, methods=['post'])
    def pin(self, request, pk=None):
        if not admin_user(request.user):
            raise PermissionDenied('Закреплять сообщения может только администратор.')
        enabled = request.data.get('pinned')
        if not isinstance(enabled, bool):
            raise ValidationError({'pinned': 'Укажите true или false.'})
        with transaction.atomic():
            # Serialize pins across this organization; keep exactly one pin.
            Organization.objects.select_for_update().get(pk=org(request.user).pk)
            row = self.get_object()
            if enabled:
                ChatMessage.objects.filter(organization=row.organization, pinned=True).update(pinned=False)
            row.pinned = enabled
            row.save(update_fields=['pinned'])
            audit(request.user, 'chat.pin' if enabled else 'chat.unpin', row.pk)
        return Response(self.get_serializer(row).data)
    def perform_create(self,serializer):
        from .media_vault import atomic_media, ingest, link_asset, upload_name
        files = self.request.FILES.getlist('files') or self.request.FILES.getlist('file')
        if len(files) > MAX_MULTIPART_FILES or any(f.size > MAX_FILE_BYTES for f in files):
            raise ValidationError(f'До 5 вложений размером до {MAX_FILE_MB} МБ каждое.')
        data = serializer.validated_data.copy()
        warehouse_code = data.pop('warehouse_item', None)
        if not files and not data.get('body', '').strip() and not (
            data.get('linked_ticket') or data.get('linked_part') or warehouse_code
        ):
            raise ValidationError('Добавьте текст, карточку или файл.')
        with atomic_media():
            company = org(self.request.user)
            author = self.request.user
            Organization.objects.select_for_update(no_key=True).get(pk=company.pk)
            expected = self.request.data.get('expected_sender')
            if expected is not None and str(expected) != str(author.pk):
                raise PermissionDenied('Учётная запись изменилась. Откройте чат заново.')
            if warehouse_code:
                from .warehouse import chat_snapshot
                # Resolve only when creating the message. Retries keep the original snapshot.
                data['warehouse_snapshot'] = lambda: chat_snapshot(company, warehouse_code)
            client_id = data.pop('client_id', None)
            if client_id:
                # The existing unique constraint also serializes concurrent retries.
                msg, created = ChatMessage.objects.get_or_create(
                    organization=company, author=author, client_id=client_id, defaults=data,
                )
                serializer.instance = msg
                if not created:
                    return
            else:
                if warehouse_code:
                    data['warehouse_snapshot'] = data['warehouse_snapshot']()
                msg = ChatMessage.objects.create(organization=company, author=author, **data)
                serializer.instance = msg
            for file in files:
                asset = ingest(self.request.user,file,chat_files=True)
                ChatAttachment.objects.create(organization=org(self.request.user),message=msg,asset=asset,
                    file=asset.file.name,content_type=asset.content_type,size=asset.size,original_name=upload_name(file))
                link_asset(self.request.user,asset,'message',msg,check=False)
            audit(self.request.user,'chat.send',msg.pk)
            from .notification_inbox import enqueue_team_chat
            enqueue_team_chat(msg)
    @action(detail=True,methods=['get'],url_path=r'attachments/(?P<attachment_id>\d+)')
    def attachment(self,request,pk=None,attachment_id=None):
        from .media import serve
        from django.shortcuts import get_object_or_404
        row = get_object_or_404(ChatAttachment,pk=attachment_id,message_id=pk,organization=org(request.user))
        return serve(row,request)
    @action(detail=False,methods=['get'])
    def export(self,request):
        if not admin_user(request.user):
            raise PermissionDenied('Выгрузка чата доступна только администратору.')
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(['Дата','Автор','Сообщение'])
        def safe(text):
            text = str(text)
            return "'"+text if text.lstrip().startswith(('=','+','-','@')) or text.startswith(('\t','\r','\n')) else text
        for msg in self.get_queryset().iterator(chunk_size=100):
            writer.writerow([timezone.localtime(msg.created_at).isoformat(),safe((msg.author.get_full_name() or msg.author.username) if msg.author else 'Удалённый пользователь'),safe(msg.text_summary)])
        audit(request.user,'chat.export')
        response = HttpResponse('\ufeff'+output.getvalue(),content_type='text/csv; charset=utf-8')
        response['Content-Disposition']='attachment; filename="chat.csv"'
        response['Cache-Control']='private, no-store'
        return response


class DocumentViewSet(TenantViewSet):
    queryset = Document.objects.filter(deleted_at__isnull=True)
    serializer_class = DocumentSerializer
    http_method_names = ['get','post','patch','put','delete','head','options']
    @transaction.atomic
    def destroy(self, request, *args, **kwargs):
        if role(request.user) not in ('ADMIN', 'DIRECTOR'):
            raise PermissionDenied('Удалять документы может администратор или руководитель.')
        reason = str(request.data.get('reason', '')).strip()
        if not 5 <= len(reason) <= 1000:
            raise ValidationError({'reason': 'Укажите причину удаления (5–1000 символов).'})
        from django.shortcuts import get_object_or_404
        Organization.objects.select_for_update().get(pk=org(request.user).pk)
        document = get_object_or_404(self.get_queryset().select_for_update(), pk=kwargs['pk'])
        document.deleted_at, document.deleted_by, document.deletion_reason = timezone.now(), request.user, reason
        document.save(update_fields=['deleted_at', 'deleted_by', 'deletion_reason'])
        audit(request.user, 'document.delete', document.pk, {'reason': reason})
        return Response(status=204)
    @transaction.atomic
    def perform_create(self,serializer):
        Organization.objects.select_for_update().get(pk=org(self.request.user).pk)
        folder = serializer.validated_data.get('folder')
        if folder and folder.__class__.objects.filter(pk=folder.pk, deleted_at__isnull=False).exists():
            raise ValidationError('Папка удалена. Обновите список.')
        if not serializer.validated_data.get('file'):
            raise ValidationError({'file': 'Выберите файл для загрузки.'})
        document = serializer.save(organization=org(self.request.user))
        audit(self.request.user,'document.create',document.pk)
    def perform_update(self,serializer):
        from django.utils.dateparse import parse_datetime
        saved_file = None
        old_name = None
        try:
            with transaction.atomic():
                Organization.objects.select_for_update().get(pk=org(self.request.user).pk)
                folder = serializer.validated_data.get('folder', serializer.instance.folder)
                if folder and folder.__class__.objects.filter(pk=folder.pk, deleted_at__isnull=False).exists():
                    raise ValidationError('Папка удалена. Обновите список.')
                current = Document.objects.select_for_update().get(pk=serializer.instance.pk,organization=org(self.request.user))
                expected = self.request.data.get('expected_updated_at')
                if expected and parse_datetime(str(expected)) != current.updated_at:
                    raise ValidationError('Документ уже изменён другим сотрудником. Обновите список и откройте его заново.')
                old_name = current.file.name
                DocumentRevision.objects.create(document=current,title=current.title,manufacturer=current.manufacturer,
                    model=current.model,documentation_tags=current.documentation_tags,
                    file=current.file.name,changed_by=self.request.user)
                serializer.instance = current
                fields = list(serializer.validated_data)
                replacement = serializer.validated_data.pop('file',None)
                if replacement:
                    current.file.save(replacement.name,replacement,save=False)
                    saved_file = current.file
                document = serializer.save(updated_at=timezone.now())
                saved_file = document.file
                audit(self.request.user,'document.update',document.pk,{'fields':fields,'file_replaced':replacement is not None})
        except Exception:
            if saved_file and saved_file.name != old_name:
                saved_file.delete(save=False)
            raise
    @action(detail=True,methods=['get'])
    def download(self,request,pk=None):
        doc = self.get_object()
        from .document_files import document_file_response
        return document_file_response(doc, attachment=request.query_params.get('preview') != '1')


@api_view(['GET'])
@permission_classes([MemberAccess])
def audit_events(request):
    if not admin_user(request.user):
        raise PermissionDenied()
    return Response(list(AuditEvent.objects.filter(organization=org(request.user)).values('id','created_at','action','object_id','actor_id')[:200]))


@api_view(['GET'])
@permission_classes([MemberAccess])
def push_public_key(request):
    from .push_notifications import push_config
    config = push_config()
    return Response({'enabled': config['enabled'],
                     'public_key': config['public_key'] if config['enabled'] else ''})


@api_view(['POST', 'DELETE'])
@permission_classes([MemberAccess])
def push_subscription(request):
    from .push_notifications import register_subscription, unregister_subscription
    if request.method == 'DELETE':
        expected = request.data.get('expected_user')
        if expected is not None and str(expected) != str(request.user.pk):
            raise PermissionDenied('Учётная запись изменилась. Откройте настройки заново.')
        from .push_notifications import valid_endpoint
        endpoint = request.data.get('endpoint', '')
        if not valid_endpoint(endpoint):
            raise ValidationError('Некорректный адрес подписки.')
        unregister_subscription(request.user, endpoint)
        return Response(status=204)
    register_subscription(request.user, request.data)
    return Response({'ok': True}, status=201)



class DutySwapViewSet(mixins.ListModelMixin, GenericViewSet):
    permission_classes = [MemberAccess]
    queryset = DutySwap.objects.select_related('shift','source_technician','target_technician')
    def get_queryset(self):
        return self.queryset.filter(organization=org(self.request.user)).order_by('-pk')
    def list(self,request):
        from .duty_flow import swap_data
        return Response([swap_data(row) for row in self.get_queryset()[:200]])
    @action(detail=True,methods=['post'])
    def accept(self,request,pk=None):
        from .duty_flow import resolve_swap, swap_data
        self.get_object()
        return Response(swap_data(resolve_swap(request.user,pk,True)))
    @action(detail=True,methods=['post'])
    def cancel(self,request,pk=None):
        from .duty_flow import resolve_swap, swap_data
        self.get_object()
        return Response(swap_data(resolve_swap(request.user,pk,False)))
