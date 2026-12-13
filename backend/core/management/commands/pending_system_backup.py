"""Read a pending backup request for the root-owned host timer."""
import json

from django.core.management.base import BaseCommand

from core.system_backups import recent_request


class Command(BaseCommand):
    def add_arguments(self, parser):
        parser.add_argument('--after', type=int, default=0)

    def handle(self, *args, **options):
        request = recent_request(max(0, options['after']))
        self.stdout.write(json.dumps(request.pk if request else None))
