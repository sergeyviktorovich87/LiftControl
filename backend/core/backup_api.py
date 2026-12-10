from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from django.db import transaction
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import BasePermission
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Organization, OrganizationBackup, OrganizationBackupSchedule, AuditEvent
from .organization_archive import archive_path


class IsPlatformOwner(BasePermission):
    def has_permission(self, request, view):
        return request.user.is_active and request.user.is_superuser


class PlatformView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsPlatformOwner]


class Selection(serializers.Serializer):
    organizations = serializers.PrimaryKeyRelatedField(many=True, queryset=Organization.objects.all(), allow_empty=False)


class ScheduleForm(serializers.ModelSerializer):
    class Meta:
        model = OrganizationBackupSchedule
        fields = ['enabled', 'all_organizations', 'organizations', 'local_time', 'timezone', 'retention_days']

    def validate_timezone(self, value):
        try:
            ZoneInfo(value)
        except (ValueError, ZoneInfoNotFoundError):
            raise serializers.ValidationError('Неизвестный часовой пояс.')
        return value

    def validate_retention_days(self, value):
        if not 1 <= value <= 3650:
            raise serializers.ValidationError('Выберите от 1 до 3650 дней.')
        return value

    def validate(self, attrs):
        if attrs.get('enabled') and not attrs.get('all_organizations') and not attrs.get('organizations'):
            raise serializers.ValidationError('Выберите организации.')
        return attrs


class Backups(PlatformView):
    def get(self, request):
        schedule, _ = OrganizationBackupSchedule.objects.get_or_create(pk=1)
        return Response(dict(organizations=Organization.objects.order_by('name').values('id','name'),
                             schedule=ScheduleForm(schedule).data,
                             jobs=OrganizationBackup.objects.order_by('-id').values(
                                 'id','organization_id','created_at','status','size','protected','mirror_status')[:200]))

    @transaction.atomic
    def post(self, request):
        form = Selection(data=request.data)
        form.is_valid(raise_exception=True)
        ids = []
        for org in set(form.validated_data['organizations']):
            job = OrganizationBackup.objects.create(organization=org, operator=request.user)
            AuditEvent.objects.create(organization=org, actor=request.user, action='backup_requested', object_id=job.pk)
            ids.append(job.pk)
        return Response({'jobs': ids}, status=202)


class Schedule(PlatformView):
    @transaction.atomic
    def put(self, request):
        schedule, _ = OrganizationBackupSchedule.objects.select_for_update().get_or_create(pk=1)
        form = ScheduleForm(schedule, data=request.data)
        form.is_valid(raise_exception=True)
        form.save()
        return Response(form.data)


class Artifact(PlatformView):
    def get(self, request, pk):
        job = get_object_or_404(OrganizationBackup, pk=pk, status='ready')
        try:
            stream = archive_path(job).open('rb')
        except FileNotFoundError:
            return Response({'detail':'Копия отсутствует в хранилище.'}, status=410)
        AuditEvent.objects.create(organization=job.organization, actor=request.user, action='backup_download', object_id=pk)
        response = FileResponse(stream, as_attachment=True, filename=archive_path(job).name)
        response['Cache-Control'] = 'private, no-store'
        return response

    def patch(self, request, pk):
        if type(request.data.get('protected')) is not bool:
            return Response({'detail':'Требуется значение protected.'}, status=400)
        with transaction.atomic():
            job = get_object_or_404(OrganizationBackup.objects.select_for_update(), pk=pk, status='ready')
            job.protected = request.data['protected']
            job.save(update_fields=['protected'])
        return Response({'protected':job.protected})
