import logging
import time

from django.core.management.base import BaseCommand

from core.duty_handover import handover_due_tickets
from core.duty_auto_accept import process_auto_acceptance
from core.inspection_reminders import enqueue_due_inspections
from core.ticket_delivery import enqueue_due_receipt_warnings

logger = logging.getLogger('liftcontrol.push')


class Command(BaseCommand):
    help = 'Queue inspection reminders, hand over duty tickets and check ticket delivery.'

    def add_arguments(self, parser):
        parser.add_argument('--once', action='store_true')

    def handle(self, *args, **options):
        checks = (
            ('duty_auto_accepted', 'duty_auto_accept_failed', process_auto_acceptance),
            ('duty_handover_processed', 'duty_handover_failed', handover_due_tickets),
            ('inspection_reminders_queued', 'inspection_reminders_failed', enqueue_due_inspections),
            ('ticket_delivery_checks', 'ticket_delivery_check_failed', enqueue_due_receipt_warnings),
        )
        while True:
            for success, failed, run in checks:
                try:
                    count = run()
                    if count:
                        logger.info('%s count=%s', success, count)
                except Exception as error:
                    if options['once']:
                        raise
                    logger.warning('%s error=%s', failed, type(error).__name__)
            if options['once']:
                return
            time.sleep(15)
