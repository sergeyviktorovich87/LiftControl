from datetime import datetime
from rest_framework.exceptions import PermissionDenied, ValidationError


def check_push_context(user, item, context):
    """Validate a notification button against the locked current work item."""
    if context is None:
        return
    if not isinstance(context, dict) or context.get('recipient') != user.pk:
        raise PermissionDenied('Уведомление другого сотрудника.')
    try:
        expected = datetime.fromisoformat(context['updated_at'])
    except (TypeError, ValueError, KeyError):
        raise ValidationError('Откройте актуальную карточку.')
    if expected != item.updated_at:
        raise ValidationError('Карточка изменилась. Проверьте её текущий статус.')
