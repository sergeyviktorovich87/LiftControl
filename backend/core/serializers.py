from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from .models import Building, Elevator, Maintenance, Technician, Ticket, DutyShift, PartRequest, ChatMessage, Document
from .document_files import is_pdf_document, validate_document_upload
from .access import admin_user, org, manager, role, technician_id


class TenantSerializer(serializers.ModelSerializer):
    def validate(self, attrs):
        organization = org(self.context['request'].user)
        for key in ('building','elevator','second_elevator','assigned_technician','assigned_to','technician'):
            item = attrs.get(key)
            if item is not None and getattr(item,'deleted_at',None):
                raise serializers.ValidationError({key:'Этот объект удалён. Выберите действующий объект.'})
            if item is not None and item.organization_id != organization.id:
                raise serializers.ValidationError({key: 'Объект другой организации недоступен.'})
        return attrs


class BuildingSerializer(TenantSerializer):
    elevators_count = serializers.SerializerMethodField()
    def get_elevators_count(self,obj):
        return obj.elevators.filter(deleted_at__isnull=True).count()
    class Meta:
        model = Building
        fields = '__all__'
        read_only_fields = ['organization','deleted_at']


class TechnicianSerializer(TenantSerializer):
    role_display = serializers.CharField(source='get_role_display', read_only=True)
    can_receive_tasks = serializers.SerializerMethodField()
    def get_can_receive_tasks(self, obj):
        from .models import Membership
        return obj.active and Membership.objects.filter(technician=obj,organization=obj.organization,role='MECHANIC',active=True,user__is_active=True).exists()
    def validate(self, attrs):
        attrs = super().validate(attrs)
        if self.instance and self.instance.active and attrs.get('active') is False:
            raise serializers.ValidationError({'active': 'Используйте «Удалить из списка» с причиной и передачей назначений.'})
        return attrs
    class Meta:
        model = Technician
        exclude = ['last_latitude','last_longitude','last_location_at']
        read_only_fields = ['organization']


class ElevatorSerializer(TenantSerializer):
    address = serializers.CharField(source='building.address', read_only=True)
    building_name = serializers.CharField(source='building.name', read_only=True)
    technician_name = serializers.CharField(source='assigned_technician.full_name', read_only=True, default='')
    def validate_documentation_tags(self, value):
        from .documentation import normalize_tags
        return normalize_tags(value)

    def validate(self, attrs):
        attrs=super().validate(attrs)
        number = attrs.get('inventory_number', getattr(self.instance, 'inventory_number', ''))
        missing = attrs.get('inventory_number_missing', getattr(self.instance, 'inventory_number_missing', False))
        if number.strip().casefold() == 'нет' or attrs.get('inventory_number_missing') is True:
            attrs.update(inventory_number='', inventory_number_missing=True)
        elif number and missing and 'inventory_number' in attrs:
            attrs['inventory_number_missing'] = False
        if self.instance and self.instance.active and attrs.get('active') is False:
            raise serializers.ValidationError({'active': 'Используйте «Удалить из списка» с обязательной причиной.'})
        organization=org(self.context['request'].user)
        for key in ('factory_number','inventory_number'):
            value=attrs.get(key,getattr(self.instance,key,None))
            if value and Elevator.objects.filter(organization=organization,deleted_at__isnull=True,**{key:value}).exclude(pk=getattr(self.instance,'pk',None)).exists():
                raise serializers.ValidationError({key:'Этот номер уже занят в организации.'})
        return attrs

    def validate_factory_number(self, value):
        return value.strip() or None if value else None

    class Meta:
        model = Elevator
        fields = '__all__'
        read_only_fields = ['organization', 'deleted_at', 'stopped_at', 'stop_reason', 'next_inspection_on']


class TicketSerializer(TenantSerializer):
    in_repair = serializers.SerializerMethodField()
    can_mark_repair = serializers.SerializerMethodField()

    def get_in_repair(self, obj):
        from .repair_state import in_repair
        return in_repair(obj)

    def get_can_mark_repair(self, obj):
        from .repair_state import can_mark_repair
        return can_mark_repair(self.context['request'].user, obj)

    can_correct = serializers.SerializerMethodField()

    def get_can_correct(self, obj):
        from .ticket_flow import can_correct_ticket
        return can_correct_ticket(self.context['request'].user, obj)

    can_identify_lift = serializers.SerializerMethodField()

    def get_can_identify_lift(self, obj):
        from .ticket_flow import can_identify_lift
        return can_identify_lift(self.context['request'].user, obj)

    assigned_to = serializers.PrimaryKeyRelatedField(queryset=Technician.objects.all(), required=False, allow_null=True)
    address = serializers.CharField(source='location_address', read_only=True)
    elevator_factory_number = serializers.CharField(source='elevator.factory_number', read_only=True, default='')
    elevator_label = serializers.CharField(source='location_label', read_only=True)
    second_elevator_label = serializers.CharField(source='second_elevator.display_number', read_only=True, default='')
    extra_elevators = serializers.PrimaryKeyRelatedField(many=True, queryset=Elevator.objects.all(), required=False)
    extra_elevator_labels = serializers.SerializerMethodField()

    def get_extra_elevator_labels(self, obj):
        return [lift.display_number for lift in obj.extra_elevators.all()]
    technician_name = serializers.CharField(source='assigned_to.full_name', read_only=True, default='')
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    created_by_name = serializers.SerializerMethodField()
    photos = serializers.SerializerMethodField()
    can_accept = serializers.SerializerMethodField()
    can_acknowledge_entrapment = serializers.SerializerMethodField()
    entrapment_acknowledged = serializers.SerializerMethodField()
    can_complete = serializers.SerializerMethodField()
    can_record_work = serializers.SerializerMethodField()
    can_cancel = serializers.SerializerMethodField()
    can_stop = serializers.SerializerMethodField()
    can_resume = serializers.SerializerMethodField()
    can_change_type = serializers.SerializerMethodField()
    can_assign = serializers.SerializerMethodField()
    delivery = serializers.SerializerMethodField()

    def get_delivery(self, obj):
        from .ticket_delivery import receipt_data
        return receipt_data(obj, self.context['request'].user)

    def get_can_change_type(self,obj):
        from .ticket_flow import can_change_ticket_type
        return can_change_ticket_type(self.context["request"].user,obj)

    def get_can_assign(self, obj):
        from .ticket_flow import can_assign_ticket
        return obj.status in (Ticket.Status.NEW, Ticket.Status.IN_PROGRESS, Ticket.Status.STOPPED, Ticket.Status.LONG_REPAIR) and can_assign_ticket(self.context['request'].user)

    def get_can_stop(self, obj):
        from .ticket_flow import can_stop_ticket
        return can_stop_ticket(self.context['request'].user, obj)

    def get_can_resume(self, obj):
        from .ticket_flow import can_finish_ticket
        return obj.status in (Ticket.Status.STOPPED, Ticket.Status.LONG_REPAIR) and can_finish_ticket(self.context['request'].user, obj)

    def get_created_by_name(self, obj):
        actor = obj.created_by
        return actor.get_full_name() or actor.username if actor else ''

    def get_photos(self, obj):
        photos = getattr(obj, 'current_photos', None)
        if photos is None:
            photos = obj.photos.filter(deleted_at__isnull=True)
        return [{'id': p.pk, 'asset_id': str(p.asset_id) if p.asset_id else None, 'url': f'/api/tickets/{obj.pk}/photos/{p.pk}/?organization={obj.organization_id}',
                 'created_at': p.created_at,
                 'uploaded_by': p.uploaded_by.get_full_name() or p.uploaded_by.username
                                if p.uploaded_by_id else 'Система'}
                for p in photos]

    def get_can_accept(self, obj):
        from .ticket_flow import can_accept_ticket
        return can_accept_ticket(self.context['request'].user, obj)

    def get_can_acknowledge_entrapment(self, obj):
        from .ticket_flow import can_acknowledge_entrapment
        return can_acknowledge_entrapment(self.context['request'].user, obj)

    def get_entrapment_acknowledged(self, obj):
        from .ticket_flow import entrapment_acknowledged
        return bool(obj.pk and entrapment_acknowledged(obj))

    def get_can_complete(self, obj):
        from .ticket_flow import can_complete_ticket
        return can_complete_ticket(self.context['request'].user, obj)

    def get_can_record_work(self, obj):
        from .ticket_flow import can_finish_ticket
        return can_finish_ticket(self.context['request'].user, obj)

    def get_can_cancel(self, obj):
        from .access import role
        from .ticket_flow import is_on_duty
        user = self.context['request'].user
        current_role = role(user)
        # Match the server transition rule; no cancellation button on archived tickets.
        if obj.status == Ticket.Status.CANCELED:
            return False
        if obj.status == Ticket.Status.DONE:
            return current_role in ('ADMIN', 'DIRECTOR')
        if current_role in ('ADMIN', 'DIRECTOR', 'DISPATCHER'):
            return True
        if '_on_duty_for_ticket_list' not in self.context:
            self.context['_on_duty_for_ticket_list'] = is_on_duty(user)
        return self.context['_on_duty_for_ticket_list']

    def to_representation(self, instance):
        result = super().to_representation(instance)
        from .ticket_flow import current_ticket_title
        result['title'] = current_ticket_title(instance)
        return result

    class Meta:
        extra_kwargs = {'title': {'required': False, 'allow_blank': True}}
        model = Ticket
        exclude = ('duty_shift',)
        read_only_fields = [
            'organization', 'created_by', 'status',
            'repair', 'completed_at', 'accepted_at', 'canceled_at',
            'canceled_by', 'cancellation_reason', 'created_at', 'updated_at',
            'stopped_at', 'stop_reason', 'long_repair_reason', 'expected_repair_date',
        ]

    def validate(self, attrs):
        attrs = super().validate(attrs)
        if not self.instance or 'title' in attrs:
            title = attrs.get('title', '').strip()
            priority = attrs.get('priority', self.instance.priority if self.instance else 'NORMAL')
            if not title and priority != 'ENTRAPMENT':
                raise serializers.ValidationError({'title': 'Укажите название заявки.'})
            attrs['title'] = title or 'Застревание'
        lift = attrs.get('elevator', self.instance.elevator if self.instance else None)
        building = attrs.get('building', self.instance.building if self.instance else None)
        if lift:
            if building and building.pk != lift.building_id:
                raise serializers.ValidationError({'elevator': 'Лифт находится в другом доме.'})
            attrs['building'] = lift.building
        other = attrs.get('second_elevator', self.instance.second_elevator if self.instance else None)
        if other:
            if attrs.get('priority', self.instance.priority if self.instance else None) == Ticket.Priority.ENTRAPMENT:
                raise serializers.ValidationError({'priority': 'Для застревания укажите один лифт или оформите отдельную заявку.'})
            if not lift or lift.pk == other.pk or lift.building_id != other.building_id:
                raise serializers.ValidationError({'second_elevator': 'Выберите два разных лифта в одном доме.'})
        extras = attrs.get('extra_elevators', list(self.instance.extra_elevators.all()) if self.instance else [])
        if extras:
            if not lift or not other or attrs.get('priority', self.instance.priority if self.instance else None) == Ticket.Priority.ENTRAPMENT:
                raise serializers.ValidationError({'extra_elevators': 'Дополнительные лифты требуют обычную заявку с двумя основными лифтами.'})
            ids = [lift.pk, other.pk] + [item.pk for item in extras]
            if len(set(ids)) != len(ids) or any(item.organization_id != lift.organization_id or item.building_id != lift.building_id or not item.active or item.deleted_at for item in extras):
                raise serializers.ValidationError({'extra_elevators': 'Выберите разные действующие лифты одного дома своей организации.'})
        return attrs


class MaintenanceSerializer(TenantSerializer):
    address = serializers.CharField(source='elevator.building.address', read_only=True)
    elevator_factory_number = serializers.CharField(source='elevator.factory_number', read_only=True)
    elevator_label = serializers.CharField(source='elevator.display_number', read_only=True)
    technician_name = serializers.CharField(source='technician.full_name', read_only=True, default='')
    class Meta:
        model = Maintenance
        fields = '__all__'
        read_only_fields = ['organization']
    def validate(self, attrs):
        attrs = super().validate(attrs)
        if attrs.get('completed_at',getattr(self.instance,'completed_at',None)) and not attrs.get('notes',getattr(self.instance,'notes','')).strip():
            raise serializers.ValidationError('Для выполненной работы нужен результат в журнале.')
        if not manager(self.context['request'].user):
            tid = technician_id(self.context['request'].user)
            if self.instance and self.instance.technician_id != tid:
                raise serializers.ValidationError('Недоступно редактирование чужой записи.')
            if self.instance and any(k not in ('notes','completed_at') for k in attrs):
                raise serializers.ValidationError('Можно изменить только результат и время выполнения.')
            if not self.instance:
                attrs.pop('technician',None)
                attrs['technician_id'] = tid
        return attrs


class DutySerializer(TenantSerializer):
    technician_name = serializers.CharField(source='technician.full_name', read_only=True)
    class Meta:
        model = DutyShift
        fields = '__all__'
        read_only_fields = ['organization','updated_at','acknowledged_at','acknowledged_by','roster_generated']
    def validate(self, attrs):
        attrs = super().validate(attrs)
        start = attrs.get('start',getattr(self.instance,'start',None))
        end = attrs.get('end',getattr(self.instance,'end',None))
        organization = org(self.context['request'].user)
        from datetime import timedelta
        from zoneinfo import ZoneInfo
        zone = ZoneInfo(organization.timezone)
        local_start = start.astimezone(zone) if start else None
        daily = local_start and local_start.time() == organization.duty_start and end == local_start + timedelta(days=1)
        if not start or not end or not (0 < (end-start).total_seconds() <= 86400 or daily):
            raise serializers.ValidationError('Проверьте время начала и конца дежурства.')
        tech = attrs.get('technician',getattr(self.instance,'technician',None))
        if not tech or not tech.active:
            raise serializers.ValidationError('Выберите действующего механика.')
        from .roster import get_config, on_leave
        if on_leave(get_config(organization), tech.pk, start, end, organization):
            raise serializers.ValidationError('Сотрудник в отпуске на эту смену.')
        if attrs.get('assignment_mode',getattr(self.instance,'assignment_mode','LIFT')) == 'DUTY':
            from .ticket_flow import eligible_assignee
            eligible_assignee(self.context['request'].user,tech.pk)
        q = DutyShift.objects.filter(organization=organization,start__lt=end,end__gt=start)
        if self.instance:
            q = q.exclude(pk=self.instance.pk)
        if q.exists():
            raise serializers.ValidationError('В организации уже назначен дежурный на это время.')
        return attrs


class PartSerializer(TenantSerializer):
    address = serializers.CharField(source='elevator.building.address', read_only=True, default='Без привязки к лифту')
    elevator_factory_number = serializers.CharField(source='elevator.factory_number', read_only=True, default='')
    elevator_label = serializers.CharField(source='elevator.display_number', read_only=True, default='')
    author_name = serializers.SerializerMethodField()
    photos = serializers.SerializerMethodField()
    can_edit = serializers.SerializerMethodField()

    def get_author_name(self, obj):
        return (obj.requested_by.get_full_name() or obj.requested_by.username) if obj.requested_by else 'Удалённый пользователь'

    def get_can_edit(self, obj):
        user = self.context['request'].user
        return (obj.status in ('NEW', 'APPROVED') and admin_user(user)) or (
            obj.status == 'NEW' and obj.requested_by_id == user.pk)

    def get_photos(self, obj):
        return [
            {'id': row.pk, 'url': f'/api/parts/{obj.pk}/photos/{row.pk}/?organization={obj.organization_id}',
             'name': row.asset.original_name, 'content_type': row.asset.content_type,
             'created_at': row.created_at}
            for row in obj.photos.all() if row.deleted_at is None
        ]

    class Meta:
        model = PartRequest
        fields = '__all__'
        read_only_fields = ['organization', 'requested_by', 'created_at', 'updated_at']

    def validate(self, attrs):
        attrs = super().validate(attrs)
        user = self.context['request'].user
        if not admin_user(user):
            if self.instance and (self.instance.requested_by_id != user.id or self.instance.status != 'NEW'):
                raise serializers.ValidationError('Можно редактировать только свою новую заявку.')
            if 'status' in attrs and attrs['status'] != 'NEW':
                raise serializers.ValidationError('Статус запроса меняет администратор.')
        if attrs.get('quantity', 1) < 1:
            raise serializers.ValidationError({'quantity': 'Количество должно быть больше нуля.'})
        if self.instance:
            changed = any(k in attrs and attrs[k] != getattr(self.instance, k)
                          for k in ('elevator', 'part', 'quantity', 'notes'))
            if hasattr(self.instance, 'warehouse_reservation'):
                if attrs.get('status') == PartRequest.Status.ISSUED:
                    raise serializers.ValidationError('Оформите выдачу резерва в разделе «Склад».')
                if changed:
                    raise serializers.ValidationError('Снимите резерв перед изменением запроса.')
            if changed and self.instance.status in ('ORDERED', 'RECEIVED', 'ISSUED'):
                raise serializers.ValidationError('Заказ уже отправлен поставщику. Создайте отдельную корректировку.')
            if changed and self.instance.status == 'APPROVED':
                attrs['status'] = 'NEW'  # Substantive edits invalidate prior approval.
        return attrs


class ChatSerializer(serializers.ModelSerializer):
    client_id = serializers.UUIDField(required=False, write_only=True)
    receipt = serializers.SerializerMethodField()
    reply = serializers.SerializerMethodField()
    reply_to = serializers.PrimaryKeyRelatedField(queryset=ChatMessage.objects.all(), required=False, allow_null=True)

    def get_reply(self, obj):
        row = obj.reply_to
        if not row or row.organization_id != obj.organization_id:
            return None
        return {'id': row.pk, 'author_name': (row.author.get_full_name() or row.author.username) if row.author else 'Удалённый пользователь',
                'body': (row.text_summary if self._warehouse_visible() else row.body)[:500] or 'Вложение'}

    def get_receipt(self, obj):
        if obj.author_id != self.context['request'].user.pk:
            return None
        from .message_receipts import summaries
        if not hasattr(self, '_receipts'):
            objects = self.instance if isinstance(self.instance, (list, tuple)) or hasattr(self.instance, 'all') else [obj]
            self._receipts = summaries(obj.organization_id, 'team_chat', [o.pk for o in objects])
        return self._receipts.get(obj.pk, {'total': 0, 'delivered': 0, 'read': 0})

    author_name = serializers.SerializerMethodField()
    author_avatar_url = serializers.SerializerMethodField()
    attachments = serializers.SerializerMethodField()
    linked_ticket = serializers.PrimaryKeyRelatedField(queryset=Ticket.objects.all(), required=False, allow_null=True)
    linked_part = serializers.PrimaryKeyRelatedField(queryset=PartRequest.objects.all(), required=False, allow_null=True)
    warehouse_item = serializers.UUIDField(required=False, write_only=True)
    reference = serializers.SerializerMethodField()

    def get_attachments(self, obj):
        from .media import attachment_data
        return [attachment_data(row, obj.pk, 'chat') for row in obj.attachments.all()]

    def get_author_name(self, obj):
        return (obj.author.get_full_name() or obj.author.username) if obj.author else 'Удалённый пользователь'

    def get_author_avatar_url(self, obj):
        from .avatars import member_avatar_urls
        if not hasattr(self, '_author_avatars'):
            rows = self.instance if isinstance(self.instance, (list, tuple)) or hasattr(self.instance, 'all') else [obj]
            self._author_avatars = member_avatar_urls(obj.organization_id, {row.author_id for row in rows})
        return self._author_avatars.get(obj.author_id)

    def _warehouse_visible(self):
        if not hasattr(self, '_warehouse_visible_cache'):
            self._warehouse_visible_cache = role(self.context['request'].user) != 'DISPATCHER'
        return self._warehouse_visible_cache

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if not self._warehouse_visible():
            data['linked_part'] = None
        return data

    def get_reference(self, obj):
        if obj.warehouse_snapshot:
            if not self._warehouse_visible():
                return None
            return {'kind': 'warehouse', **obj.warehouse_snapshot}
        if obj.linked_ticket_id and obj.linked_ticket and obj.linked_ticket.organization_id == obj.organization_id:
            ticket = obj.linked_ticket
            return {'kind': 'ticket', 'id': ticket.pk, 'title': ticket.title,
                    'status': ticket.status, 'address': ticket.location_address,
                    'elevator': ticket.location_label}
        if self._warehouse_visible() and obj.linked_part_id and obj.linked_part and obj.linked_part.organization_id == obj.organization_id:
            part = obj.linked_part
            return {'kind': 'part', 'id': part.pk, 'title': part.part,
                    'status': part.status, 'address': part.elevator.building.address if part.elevator_id else 'Без привязки к лифту',
                    'elevator': part.elevator.display_number if part.elevator_id else '', 'quantity': part.quantity}
        return None

    def validate(self, attrs):
        ticket = attrs.get('linked_ticket')
        part = attrs.get('linked_part')
        if not self._warehouse_visible() and (part is not None or attrs.get('warehouse_item') is not None):
            raise PermissionDenied('Раздел склада недоступен для этой роли.')
        reply = attrs.get('reply_to')
        if sum(value is not None for value in (ticket, part, attrs.get('warehouse_item'))) > 1:
            raise serializers.ValidationError('Укажите одну связанную запись.')
        company = org(self.context['request'].user)
        if reply is not None and reply.organization_id != company.pk:
            raise serializers.ValidationError({'reply_to': 'Сообщение недоступно в выбранной организации.'})
        if (ticket is not None and ticket.organization_id != company.pk or
                part is not None and part.organization_id != company.pk):
            raise serializers.ValidationError('Связанная запись недоступна в выбранной организации.')
        return attrs

    class Meta:
        model = ChatMessage
        fields = ['id', 'client_id', 'receipt', 'body', 'author', 'author_name', 'author_avatar_url', 'created_at', 'attachments',
                  'linked_ticket', 'linked_part', 'warehouse_item', 'reference', 'reply_to', 'reply', 'pinned']
        read_only_fields = ['id', 'author', 'created_at', 'pinned']


class DocumentSerializer(TenantSerializer):
    manufacturer = serializers.CharField(max_length=150, required=False, allow_blank=True)
    url = serializers.SerializerMethodField()
    size = serializers.SerializerMethodField()
    file = serializers.FileField(write_only=True,required=False)
    is_pdf = serializers.SerializerMethodField()

    def get_is_pdf(self, obj):
        return is_pdf_document(obj)

    def validate_file(self, value):
        return validate_document_upload(value)

    def validate_documentation_tags(self, value):
        from .documentation import normalize_tags
        return normalize_tags(value)

    def validate(self, attrs):
        attrs = super().validate(attrs)
        folder = attrs.get('folder', getattr(self.instance, 'folder', None))
        if folder and (folder.organization_id != org(self.context['request'].user).pk or folder.deleted_at):
            raise serializers.ValidationError('Папка недоступна.')
        if not (folder or attrs.get('documentation_tags', getattr(self.instance, 'documentation_tags', '')) or
                attrs.get('manufacturer', getattr(self.instance, 'manufacturer', ''))):
            raise serializers.ValidationError('Укажите производителя или теги документа.')
        return attrs

    def get_size(self, obj):
        try:
            return obj.file.size if obj.file else None
        except OSError:
            return None

    def get_url(self,obj):
        return f'/api/documents/{obj.pk}/download/?organization={obj.organization_id}'
    class Meta:
        model = Document
        fields = ['id','title','manufacturer','model','documentation_tags','folder','url','size','is_pdf','file','created_at','updated_at']
        read_only_fields = ['created_at','updated_at']

