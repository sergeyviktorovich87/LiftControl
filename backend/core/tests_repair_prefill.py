"""Server contract used by the repair form. No server policy changes."""
from . import tests_field_ops as fixture
from . import tests_duty_routing as routing_fixture
from .models import Ticket

class RepairPrefillContractTests(fixture.TestCase):
    setUp = fixture.FieldOperationsTests.setUp
    login = fixture.FieldOperationsTests.login
    shift = routing_fixture.DutyRoutingTests.shift
    create = routing_fixture.DutyRoutingTests.create

    def prepare(self, priority='NORMAL'):
        self.lift.assigned_technician = self.tech
        self.lift.save(update_fields=['assigned_technician'])
        self.shift(assignment_mode='DUTY')
        created = self.create(priority=priority)
        self.assertEqual(created.status_code,201,created.data)
        self.assertEqual(created.data['assigned_to'],self.second.pk)
        self.login(self.colleague)
        return created.data

    def post(self, row, action, body):
        return self.client.post(f'/api/tickets/{row["id"]}/{action}/',body,format='json')

    def test_explicit_choice_or_keep_duty_preserves_completion_policy(self):
        for select_pinned in (False,True):
            with self.subTest(select_pinned=select_pinned):
                # create via owner during the same duty shift
                if not select_pinned:
                    created=self.prepare()
                else:
                    self.login(self.owner)
                    r=self.create(priority='NORMAL')
                    self.assertEqual(r.status_code,201,r.data)
                    created=r.data
                    self.login(self.colleague)
                self.assertEqual(created['status'],'IN_PROGRESS')
                self.assertTrue(self.client.get(f'/api/tickets/{created["id"]}/').data['can_assign'])
                body={'reason':'Необходим ремонт привода'}
                if select_pinned:body['assigned_to']=self.tech.pk
                saved=self.post(created,'mark-repair',body)
                self.assertEqual(saved.status_code,200,saved.data)
                self.assertEqual(saved.data['assigned_to'],self.tech.pk if select_pinned else self.second.pk)
                self.login(self.worker)
                detail=self.client.get(f'/api/tickets/{created["id"]}/')
                self.assertEqual(detail.status_code,200,detail.data)
                self.assertIs(detail.data['can_complete'],select_pinned)
                finished=self.post(created,'complete',{'work_description':'Ремонт выполнен'})
                self.assertEqual(finished.status_code,200 if select_pinned else 403,finished.data)
                if select_pinned:self.assertEqual(Ticket.objects.get(pk=created['id']).status,'DONE')

    def test_entrapment_transfer_requires_release_and_new_assignee_acceptance(self):
        created=self.prepare('ENTRAPMENT')
        self.assertEqual(created['status'],'NEW')
        transfer={'description':'Ремонт дверей','assigned_to':self.tech.pk,
                  'expected_updated_at':created['updated_at']}
        refused=self.post(created,'transfer-to-repair',dict(transfer,people_released=False))
        self.assertEqual(refused.status_code,400,refused.data)
        self.assertEqual(Ticket.objects.get(pk=created['id']).priority,'ENTRAPMENT')
        saved=self.post(created,'transfer-to-repair',dict(transfer,people_released=True))
        self.assertEqual(saved.status_code,200,saved.data)
        self.assertEqual((saved.data['priority'],saved.data['status'],saved.data['assigned_to']),('NORMAL','NEW',self.tech.pk))
        self.login(self.worker)
        self.assertEqual(self.post(created,'complete',{'work_description':'Проверка выполнена'}).status_code,403)
        self.assertEqual(self.post(created,'accept',{}).status_code,200)
        self.assertEqual(self.post(created,'complete',{'work_description':'Проверка выполнена'}).status_code,200)
        self.login(self.owner,self.other)
        self.assertEqual(self.client.get(f'/api/tickets/{created["id"]}/').status_code,404)
