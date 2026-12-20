from contextlib import contextmanager
from contextvars import ContextVar

from rest_framework.permissions import BasePermission, SAFE_METHODS
from rest_framework.exceptions import PermissionDenied
from .models import Organization, Membership, AuditEvent


_list_membership=ContextVar('ticket_list_membership',default=None)


@contextmanager
def ticket_list_membership_snapshot(user):
    """Reuse member flags for one authorized, read-only ticket response."""
    key=(user,getattr(user,'_organization_id',None))
    token=_list_membership.set((*key,membership(user)))
    try:
        yield
    finally:
        _list_membership.reset(token)


def memberships(user):
    return Membership.objects.filter(user=user, active=True).select_related('organization', 'technician').exclude(
        role='MECHANIC', technician__isnull=True
    ).exclude(role='MECHANIC', technician__active=False)


def membership(user):
    selected = getattr(user, '_organization_id', None)
    local = _list_membership.get()
    if local is not None and local[0] is user and local[1] == selected:
        return local[2]
    rows = memberships(user)
    if selected is not None:
        rows = rows.filter(organization_id=selected)
    for m in rows.order_by('id'):
        if not m.technician_id or m.technician.organization_id == m.organization_id:
            return m
    return None


def select_organization(request):
    # Explicit request scope prevents cross-tab races when switching organizations.
    selected = request.headers.get('X-Organization-ID')
    if not selected and request.method in SAFE_METHODS:
        selected = request.query_params.get('organization')
    if not selected:
        selected = request.session.get('organization_id')
        if selected and not request.user.is_superuser and not memberships(request.user).filter(organization_id=selected).exists():
            selected = None  # Recover an old session after membership revocation.
    if selected:
        try:
            selected = int(selected)
            if selected <= 0:
                raise ValueError()
        except (TypeError, ValueError, OverflowError):
            raise PermissionDenied('Некорректная организация.')
    request.user._organization_id = selected
    if selected and not request.user.is_superuser and not membership(request.user):
        raise PermissionDenied('Нет доступа к выбранной организации.')


def org(user):
    m = membership(user)
    if m:
        return m.organization
    if user.is_superuser:
        selected = getattr(user, '_organization_id', None)
        organization = Organization.objects.filter(pk=selected).first() if selected else Organization.objects.order_by('id').first()
        if organization:
            return organization
    raise PermissionDenied('Нет действующего доступа к организации.')


def role(user):
    if user.is_superuser:
        return 'ADMIN'
    m = membership(user)
    return m.role if m else ''


def manager(user):
    return role(user) in ('ADMIN', 'DIRECTOR', 'DISPATCHER')


def admin_user(user):
    return role(user) == 'ADMIN'


def commissioning_access(user):
    if user.is_superuser:
        return True
    m = membership(user)
    return bool(m and (m.role in ('ADMIN', 'DIRECTOR') or m.can_commissioning))


def technician_id(user):
    m = membership(user)
    return m.technician_id if m else None


def dispatcher_restricted_resource(path):
    # DRF's optional .json suffix must not bypass the same resource rule.
    segments = [part.split('.', 1)[0] for part in path.removeprefix('/api/').strip('/').split('/')]
    section = segments[0]
    return (section in ('warehouse', 'parts', 'documents', 'document-folders',
                        'lift-documents', 'lift-document-folders')
            or section == 'elevators' and len(segments) >= 3 and segments[2] == 'documents'
            or section == 'maintenance' and len(segments) >= 3 and segments[2] == 'journal')


class MemberAccess(BasePermission):
    def has_permission(self, request, view):
        if not (request.user.is_authenticated and request.user.is_active):
            return False
        select_organization(request)
        current = membership(request.user)
        if current and current.role == 'DISPATCHER' and not request.user.is_superuser and dispatcher_restricted_resource(request.path):
            return False
        if current and current.role == 'ADJUSTER' and not request.user.is_superuser:
            # External adjusters must never enter maintenance, tickets, tasks,
            # chat, media library or staff APIs through a direct URL.
            route = request.path.removeprefix('/api/')
            exact = {'presence/', 'me/', 'me/avatar/', 'organizations/', 'organizations/switch/',
                     'organizations/join/', 'logout/',
                     'mobile/push/', 'mobile/push/self/', 'notification-preferences/',
                     'push/public-key/', 'push/subscription/', 'push/status/', 'push/test/'}
            limited_prefixes = ('planning/notifications/', 'vacations/', 'commissioning/', 'notifications/', 'updates/', 'mobile/sessions/')
            test_status = route.startswith('push/test/') and route.removeprefix('push/test/').rstrip('/').isdigit()
            inbox_push = route.startswith('push/inbox/') and route.removeprefix('push/inbox/').rstrip('/').isdigit()
            if route not in exact and not route.startswith(limited_prefixes) and not (test_status or inbox_push):
                return False
            if route == 'organizations/' and request.method != 'GET':
                return False
        return bool(request.user.is_superuser or current)


class ManagerWrite(MemberAccess):
    def has_permission(self, request, view):
        return super().has_permission(request, view) and (request.method in SAFE_METHODS or manager(request.user))


class OwnerWrite(MemberAccess):
    def has_permission(self,request,view):
        return super().has_permission(request,view) and (request.method in SAFE_METHODS or role(request.user) in ('ADMIN','DIRECTOR'))


def audit(user, action, obj_id='', details=None):
    return AuditEvent.objects.create(organization=org(user), actor=user, action=action, object_id=str(obj_id), details=details or {})
