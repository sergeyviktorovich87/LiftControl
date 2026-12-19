from django.urls import include,path
from rest_framework.routers import DefaultRouter
from . import views, organizations, mobile_auth, native_push, updates, system_updates
from . import notification_preferences, mobile_sync, self_push, ticket_delivery, duty_analytics, roster, vacations, duty_planning, planning_push
from . import avatars, mechanics, webpush_health, duty_routing, inspection_exchange, system_backups, warehouse
from .work_orders import TaskViewSet
router = DefaultRouter()
router.register('tasks',TaskViewSet)
mobile_urls = [
    path('mobile/sync/', mobile_sync.synchronize),
    path('mobile/ticket-delivery/', ticket_delivery.acknowledge),
    path('mobile/ticket-delivery/push/', ticket_delivery.acknowledge_push),
    path('staff/', mechanics.staff),
    path('staff/<int:user_id>/avatar/', avatars.staff_avatar, name='staff-avatar'),
    path('me/avatar/', avatars.own_avatar, name='own-avatar'),
    path('mechanics/overview/', mechanics.overview),
    path('mechanics/<int:pk>/lifts/', mechanics.lifts),
    path('mechanics/<int:pk>/lifts/export/', mechanics.export),
    path('mechanics/<int:pk>/assignments/', mechanics.assign),
    path('analytics/duty/', duty_analytics.summary),
    path('planning/notifications/<int:pk>/', planning_push.content),
    path('vacations/', vacations.requests),
    path('vacations/export/', vacations.export),
    path('vacations/<int:pk>/', vacations.detail),
    path('duty/routing/', duty_routing.settings),
    path('duty/planner/', duty_planning.draft),
    path('duty/planner-preview/', duty_planning.preview),
    path('duty/planner-publish/', duty_planning.publish),
    path('duty/roster/', roster.roster),
    path('duty/roster-settings/', roster.settings),
    path('duty/roster-publish/', roster.publish),
    path('mobile/push/', native_push.device),
    path('mobile/push/self/', self_push.feed),
    path('mobile/login/', mobile_auth.MobileLogin.as_view()),
    path('mobile/logout/', mobile_auth.MobileLogout.as_view()),
    path('mobile/sessions/', mobile_auth.MobileSessions.as_view()),
    path('mobile/sessions/<int:session_id>/revoke/', mobile_auth.MobileRevoke.as_view()),
]
for name,view in [('buildings',views.BuildingViewSet),('elevators',views.ElevatorViewSet),('technicians',views.TechnicianViewSet),('tickets',views.TicketViewSet),('maintenance',views.MaintenanceViewSet),('duty',views.DutyViewSet),('duty-swaps',views.DutySwapViewSet),('parts',views.PartViewSet),('chat',views.ChatViewSet),('documents',views.DocumentViewSet)]:
    router.register(name,view)
urlpatterns = [path('organizations/',organizations.organizations),path('organizations/<int:organization_id>/',organizations.update_organization),path('organizations/switch/',organizations.switch_organization),path('organizations/join/',organizations.join_organization),path('organizations/invites/',organizations.organization_invites),path('organizations/invites/<int:invite_id>/revoke/',organizations.revoke_invite),path('organizations/members/',organizations.organization_members),path('organizations/members/create/',organizations.create_employee_account),path('organizations/members/<int:member_id>/',organizations.update_member),path('organizations/members/<int:member_id>/password-setup/', organizations.reissue_employee_password_setup),path('push/public-key/',views.push_public_key),path('push/subscription/',views.push_subscription),path('health/',views.health),path('me/',views.me),path('logout/',views.sign_out),path('dashboard/',views.dashboard),path('audit/',views.audit_events),path('',include(router.urls))]
urlpatterns = mobile_urls + urlpatterns
urlpatterns += [path('notification-preferences/',notification_preferences.preferences)]
urlpatterns += [path('updates/system/', system_updates.system_update),
                path('updates/', updates.catalogue),
                path('updates/<str:kind>/download/', updates.download_release)]
from . import media_api
from . import maintenance_pdf
from . import lift_documents, lift_document_folders
urlpatterns += [
    path('maintenance/<int:elevator_id>/journal/', maintenance_pdf.maintenance_journal),
    path('maintenance/<int:elevator_id>/journal/pdf/', maintenance_pdf.maintenance_pdf),
    path('lift-document-folders/', lift_document_folders.explorer),
    path('lift-documents/', lift_documents.documents),
    path('lift-documents/<int:document_id>/', lift_documents.remove),
    path('lift-documents/<int:document_id>/pdf/', lift_documents.pdf),
    path('lift-inspections/<int:elevator_id>/', lift_documents.inspection),
]
urlpatterns += [path('media/',media_api.catalogue),path('media/stats/',media_api.statistics),
    path('media/uploads/',media_api.upload),path('media/<uuid:asset_id>/links/',media_api.attach),
    path('media/<uuid:asset_id>/<str:variant>/',media_api.download)]


from . import commissioning, notification_inbox, message_receipts, notification_content, receipt_details, home_condition, private_chat
from . import home_feed
urlpatterns += [
    path('home/feed/', home_feed.feed),
    path('home/settings/', home_feed.settings),
    path('notifications/receipts/', message_receipts.acknowledge),
    path('notifications/receipts/details/', receipt_details.details),
    path('home/condition/', home_condition.condition),
    path('home/attention/<int:pk>/', home_condition.attention_tickets),
    path('mobile/push/content/', notification_content.fetch_content),
    path('push/ticket/<int:pk>/', notification_content.web_ticket),
    path('push/action-session/', notification_content.action_session),
    path('notifications/', notification_inbox.inbox),
    path('notifications/revision/', notification_inbox.revision),
    path('notifications/counts/', notification_inbox.counts),
    path('notifications/sounds/', notification_inbox.sound_events),
    path('notifications/read-all/', notification_inbox.mark_all_read),
    path('notifications/read-chat/', notification_inbox.read_chat),
    path('notifications/read-push/', notification_inbox.read_push),
    path('notifications/<int:notification_id>/read/', notification_inbox.mark_read),
]
urlpatterns += [
    path('commissioning/', commissioning.projects),
    path('commissioning/chat/', commissioning.team_chat),
    path('commissioning/chat/pinned/', commissioning.team_pinned),
    path('commissioning/chat/sync/', commissioning.team_chat_sync),
    path('commissioning/chat/<int:message_id>/pin/', commissioning.pin_team_message),
    path('commissioning/avatars/<int:user_id>/', avatars.commissioning_avatar, name='commissioning-avatar'),
    path('commissioning/chat/<int:message_id>/', commissioning.team_message),
    path('commissioning/chat/<int:message_id>/photos/<int:photo_id>/', commissioning.team_photo),
    path('commissioning/chat/<int:message_id>/photos/<int:photo_id>/preview/', commissioning.team_photo, {'preview': True}),
    path('commissioning/assignees/', commissioning.assignees),
    path('commissioning/<int:pk>/', commissioning.project),
    path('commissioning/<int:pk>/photos/<int:photo_id>/', commissioning.photo),
    path('commissioning/<int:pk>/photos/<int:photo_id>/preview/', commissioning.photo, {'preview': True}),
    path('commissioning/<int:pk>/sync/', commissioning.sync_record),
    path('commissioning/<int:pk>/lifts/', commissioning.add_lift),
    path('commissioning/<int:pk>/lifts/<int:lift_id>/', commissioning.edit_lift),
    path('commissioning/<int:pk>/lifts/<int:lift_id>/assign/', commissioning.assign),
    path('commissioning/<int:pk>/lifts/<int:lift_id>/progress/', commissioning.update_progress),
    path('commissioning/<int:pk>/lifts/<int:lift_id>/nameplates/', commissioning.nameplates),
    path('commissioning/<int:pk>/lifts/<int:lift_id>/nameplates/<int:nameplate_id>/photo/', commissioning.nameplate_photo),
    path('commissioning/<int:pk>/lifts/<int:lift_id>/nameplates/<int:nameplate_id>/photo/preview/', commissioning.nameplate_photo, {'preview': True}),
    path('commissioning/<int:pk>/lift-requests/', commissioning.request_lift),
    path('commissioning/<int:pk>/lift-requests/<int:request_id>/decision/', commissioning.decide_lift),
    path('commissioning/<int:pk>/expense-requests/', commissioning.request_expense),
    path('commissioning/<int:pk>/expense-requests/<int:request_id>/decision/', commissioning.decide_expense_request),
    path('commissioning/<int:pk>/expenses/', commissioning.add_expense),
    path('commissioning/<int:pk>/expenses/<int:expense_id>/receipt/', commissioning.receipt),
    path('commissioning/<int:pk>/expenses/<int:expense_id>/upload/', commissioning.upload_receipt),
    path('commissioning/<int:pk>/expenses/<int:expense_id>/reimburse/', commissioning.reimburse),
    path('commissioning/<int:pk>/needs/', commissioning.add_need),
    path('commissioning/<int:pk>/needs/<int:need_id>/report-resolution/', commissioning.report_need_resolution),
    path('commissioning/<int:pk>/needs/<int:need_id>/resolve/', commissioning.resolve_need),
    path('commissioning/<int:pk>/extra-work/', commissioning.add_extra),
    path('commissioning/<int:pk>/extra-work/<int:extra_id>/decision/', commissioning.decide_extra),
    path('commissioning/<int:pk>/messages/', commissioning.send_message),
    path('commissioning/<int:pk>/archive/', commissioning.archive_project),
]
for scope, prefix in private_chat.PREFIX.items():
    kwargs = {'scope': scope}
    urlpatterns += [
        path(prefix, private_chat.dialogs, kwargs),
        path(prefix+'participants/', private_chat.participants, kwargs),
        path(prefix+'<int:dialog_id>/', private_chat.dialog, kwargs),
        path(prefix+'<int:dialog_id>/messages/', private_chat.messages, kwargs),
        path(prefix+'<int:dialog_id>/search/', private_chat.search, kwargs),
        path(prefix+'<int:dialog_id>/read/', private_chat.read, kwargs),
        path(prefix+'<int:dialog_id>/attachments/<int:attachment_id>/', private_chat.attachment, kwargs),
    ]

from . import document_folders
urlpatterns += [path("document-folders/", document_folders.explorer)]

urlpatterns += [path('push/status/',webpush_health.status),path('push/test/',webpush_health.test_push),path('push/test/<int:pk>/',webpush_health.test_status),path('push/received/',webpush_health.received)]

urlpatterns += [path('push/inbox/<int:pk>/',planning_push.inbox_content)]

urlpatterns += [
    path('data/inspections/export/', inspection_exchange.export),
    path('data/inspections/preview/', inspection_exchange.preview),
    path('data/inspections/apply/', inspection_exchange.apply),
    path('data/backups/', system_backups.backups),
    path('data/backups/<str:name>/', system_backups.download),
]

urlpatterns += [
    path("warehouse/", warehouse.items),
    path("warehouse/movements/", warehouse.movements),
    path("warehouse/items/<uuid:code>/", warehouse.item_detail),
    path("warehouse/items/<uuid:code>/photo/", warehouse.photo),
    path("warehouse/items/<uuid:code>/qr/", warehouse.create_qr),
    path("warehouse/items/<uuid:code>/label.pdf", warehouse.print_label),
    path("warehouse/items/<uuid:code>/operations/", warehouse.operate),
]

from . import product_feedback
urlpatterns += [
    path('feedback/', product_feedback.collection),
    path('feedback/<uuid:feedback_id>/', product_feedback.detail),
    path('feedback/<uuid:feedback_id>/photo/', product_feedback.photo, name='product-feedback-photo'),
]
