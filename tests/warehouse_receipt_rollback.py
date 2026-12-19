"""Synthetic forward-migration / old-code rollback smoke. Not a production tool."""
import os
from pathlib import Path
import re
import sys
from uuid import UUID

backend = Path(os.environ.get('WAREHOUSE_BACKEND', Path(__file__).resolve().parents[1]/'backend')).resolve()
if not (backend/'liftcontrol'/'settings.py').is_file():
    raise RuntimeError('Missing LiftControl backend')
sys.path.insert(0,str(backend))
os.environ['DJANGO_SETTINGS_MODULE']='liftcontrol.settings'

import django
django.setup()
from django.contrib.auth import get_user_model
from django.db.migrations.recorder import MigrationRecorder
from rest_framework.test import APIClient
from core.models import Membership, Organization, Technician, WarehouseItem, WarehouseMovement

mode = sys.argv[1]
assert mode in {'baseline', 'new', 'old', 'restored'}
# The checkout's independent deployment marker must agree with the live API.
# Retain the released .118 expectation for both older-code phases.
expected_version = '0.13.118'
if mode in {'new', 'restored'}:
    marker = Path(__file__).resolve().parents[1]/'deploy'/'offline'/'release-version.txt'
    expected_version = marker.read_text(encoding='utf-8').strip()
    assert re.fullmatch(r'\d+\.\d+\.\d+', expected_version), expected_version
    assert tuple(map(int, expected_version.split('.'))) > (0, 13, 118), expected_version
migration = ('core','0051_warehouse_receive_permission')
token = UUID('a1f5a982-3751-4d4a-9dba-ca3b14736e31')
users = get_user_model()


def api(name, organization):
    client=APIClient()
    client.force_authenticate(users.objects.get(username=name))
    client.credentials(HTTP_X_ORGANIZATION_ID=str(organization.pk))
    return client


if mode=='baseline':
    assert migration not in MigrationRecorder.Migration.objects.values_list('app','name')
    company=Organization.objects.create(name='Synthetic warehouse rollback')
    mechanic=users.objects.create_user(username='synthetic-receiver')
    tech=Technician.objects.create(organization=company,full_name='Synthetic receiver')
    Membership.objects.create(user=mechanic,organization=company,role='MECHANIC',technician=tech)
    owner=users.objects.create_user(username='synthetic-owner')
    Membership.objects.create(user=owner,organization=company,role='ADMIN')
    WarehouseItem.objects.create(organization=company,name='Synthetic pulley',article='SYNTH-118',on_hand=8)
    health=api('synthetic-owner',company).get('/api/health/')
    assert health.status_code==200 and health.json()['version']==expected_version, (expected_version, health.content)
else:
    assert migration in MigrationRecorder.Migration.objects.values_list('app','name')
    item=WarehouseItem.objects.get(article='SYNTH-118')
    company=item.organization
    mechanic=api('synthetic-receiver',company)
    owner=api('synthetic-owner',company)
    health=owner.get('/api/health/')
    assert health.status_code==200 and health.json()['version']==expected_version, (expected_version, health.content)
    path=f'/api/warehouse/items/{item.code}/operations/'
    original={'kind':'receive','quantity':3,'token':str(token)}
    if mode=='new':
        member=Membership.objects.get(user__username='synthetic-receiver',organization=company)
        assert not member.can_warehouse_receive
        assert mechanic.post(path,original,format='json').status_code==403
        updated=owner.patch(f'/api/organizations/members/{member.pk}/',{
            'can_warehouse_receive':True,'expected_can_warehouse_receive':False,
        },format='json')
        assert updated.status_code==200, updated.content
        accepted=mechanic.post(path,original,format='json')
        replay=mechanic.post(path,original,format='json')
        assert accepted.status_code==200 and replay.status_code==200
        assert replay.data['movement']['id']==accepted.data['movement']['id']
        assert WarehouseMovement.objects.filter(item=item).count()==1
    elif mode=='old' or mode=='restored':
        item.refresh_from_db()
        movement=WarehouseMovement.objects.get(item=item,token=token)
        assert item.on_hand==11 and movement.quantity==3 and movement.actor.username=='synthetic-receiver'
        assert mechanic.get('/api/warehouse/').status_code==200
        if mode=='old':
            # Old models omit the additive field. Its DB default must work.
            legacy=users.objects.create_user(username='synthetic-legacy-add')
            Membership.objects.create(user=legacy,organization=company,role='DISPATCHER')
            assert mechanic.post(path,{'kind':'receive','quantity':1,
                                       'token':'3af5b82b-aeaa-4ca6-8ca6-eae3b80af6e7'},format='json').status_code==403
        else:
            assert not Membership.objects.get(user__username='synthetic-legacy-add',organization=company).can_warehouse_receive
            assert Membership.objects.get(user__username='synthetic-receiver',organization=company).can_warehouse_receive
            assert WarehouseMovement.objects.filter(item=item).count()==1
            assert mechanic.post(path,original,format='json').data['movement']['id']==movement.pk
    else:
        raise ValueError(mode)
print('PASS synthetic warehouse lifecycle '+mode)
