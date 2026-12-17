import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:liftcontrol_mobile/core/api.dart';
import 'package:liftcontrol_mobile/core/controller.dart';
import 'package:liftcontrol_mobile/core/diagnostics.dart';
import 'package:liftcontrol_mobile/core/storage.dart';
import 'package:liftcontrol_mobile/ui/chat.dart';

class _Controller extends LiftController {
  _Controller({bool enabled = true})
    : super(store: MemoryStore(), log: Diagnostics(MemoryStore())) {
    organization = 7;
    organizations = [
      {'id': 7, 'name': 'Мегаполис'},
      {'id': 8, 'name': 'Эверест'},
    ];
    online = true;
    session = {'token': 'widget-test'};
    snapshot = {
      'chat': <Json>[],
      'me': {
        'id': 1,
        'name': 'Тестовый руководитель',
        'can_commissioning': true,
        if (enabled) 'private_chat_api': 1,
      },
    };
  }

  static const peerName = 'Алексей Константинович с очень длинным именем';
  static const peer = {'id': 2, 'name': peerName, 'role': 'ADJUSTER'};
  static const people = [
    {'id': 1, 'name': 'Тестовый руководитель', 'role': 'ADMIN'},
    peer,
  ];
  Json get dialog => {
    'id': 92,
    'participant': peer,
    'last_message': null,
    'unread': 1,
  };
  final requests = <({String path, String method, Json? data, int? org})>[];
  final messages = <Json>[
    {
      'id': 10,
      'author': 2,
      'author_name': peerName,
      'created_at': '2026-12-17T10:00:00Z',
      'body': 'Проверили список',
      'attachments': <Json>[],
    },
  ];

  @override
  Future<void> refresh() async => notifyListeners();

  void changeOrg() {
    organization = 8;
    notifyListeners();
  }

  @override
  Future<dynamic> request(
    String path, {
    String method = 'GET',
    Json? data,
    int? expectedOrganization,
  }) async {
    requests.add((
      path: path,
      method: method,
      data: data,
      org: expectedOrganization,
    ));
    final uri = Uri.parse(path);
    final route = uri.path.replaceFirst('commissioning/', '');
    switch (route) {
      case 'chat/':
        return <Json>[];
      case 'chat-private/participants/':
        return {'participants': people, 'total': 2};
      case 'chat-private/':
        if (method == 'POST') return {'dialog': dialog};
        return {
          'dialogs': [dialog],
          'unread': 1,
        };
      case 'chat-private/92/':
        return {'dialog': dialog, 'participants': people};
      case 'chat-private/92/search/':
        return {
          'messages': [messages.first],
          'next_before': null,
        };
      case 'chat-private/92/read/':
        return {};
      case 'chat-private/92/messages/':
        if (method == 'POST') {
          final row = {
            'id': 11,
            'author': 1,
            'created_at': '2026-12-17T10:01:00Z',
            'body': data!['body'],
            'attachments': <Json>[],
            'read_at': '2026-12-17T10:02:00Z',
          };
          messages.add(row);
          return {'message': row};
        }
        return {'messages': messages, 'next_before': null};
      default:
        throw StateError('Unexpected route: $path');
    }
  }
}

void main() {
  for (final commissioning in [false, true]) {
    testWidgets(
      'Private chat starts from real group header (commissioning=$commissioning)',
      (tester) async {
        tester.view.physicalSize = const Size(390, 844);
        tester.view.devicePixelRatio = 1;
        tester.platformDispatcher.textScaleFactorTestValue = 1.25;
        addTearDown(tester.view.resetPhysicalSize);
        addTearDown(tester.view.resetDevicePixelRatio);
        addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
        final c = _Controller();
        final root = commissioning
            ? 'commissioning/chat-private/'
            : 'chat-private/';
        await tester.pumpWidget(
          MaterialApp(
            theme: commissioning ? ThemeData.dark() : ThemeData.light(),
            home: ChatPage(controller: c, commissioning: commissioning),
          ),
        );
        await tester.pumpAndSettle();
        expect(
          find.text(commissioning ? 'Чат наладчиков' : 'Чат'),
          findsOneWidget,
        );
        expect(find.text('Личные 1'), findsOneWidget);
        await tester.tap(find.text('Мегаполис · Участники'));
        await tester.pumpAndSettle();
        expect(find.text('Кто имеет доступ к чату'), findsOneWidget);
        expect(find.byTooltip('Новый диалог'), findsNothing);
        expect(find.text('Тестовый руководитель (вы)'), findsOneWidget);
        await tester.tap(find.byTooltip('Закрыть'));
        await tester.pumpAndSettle();

        await tester.tap(find.byKey(const Key('chat-private-inbox')));
        await tester.pumpAndSettle();
        await tester.tap(find.byTooltip('Новый диалог'));
        await tester.pumpAndSettle();
        expect(find.text('Тестовый руководитель (вы)'), findsNothing);
        await tester.tap(find.text(_Controller.peerName).last);
        await tester.pumpAndSettle();
        final contextLabel =
            'Личный · Мегаполис · '
            '${commissioning ? "Пусконаладка" : "Эксплуатация"}';
        expect(find.text(contextLabel), findsOneWidget);
        expect(find.text('Проверили список'), findsOneWidget);
        await tester.tap(find.text(contextLabel));
        await tester.pumpAndSettle();
        expect(find.text('Участники личного диалога'), findsOneWidget);
        expect(find.text('Тестовый руководитель (вы)'), findsOneWidget);
        await tester.tap(find.byTooltip('Закрыть'));
        await tester.pumpAndSettle();

        await tester.enterText(
          find.byKey(const Key('private-chat-input')),
          'Принял',
        );
        await tester.pumpAndSettle();
        await tester.tap(find.byTooltip('Отправить'));
        await tester.pumpAndSettle();
        expect(find.text('Принял'), findsOneWidget);
        expect(find.text('Прочитано'), findsOneWidget);
        final send = c.requests.singleWhere(
          (r) =>
              Uri.parse(r.path).path == '${root}92/messages/' &&
              r.method == 'POST',
        );
        expect(
          send.data?['client_id'],
          matches(
            RegExp(
              r'^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$',
            ),
          ),
        );
        expect(send.data?['expected_sender'], 1);
        expect(send.org, 7);

        await tester.tap(find.byTooltip('Поиск в диалоге'));
        await tester.pumpAndSettle();
        await tester.enterText(find.byType(TextField), 'список');
        await tester.pump(const Duration(milliseconds: 310));
        await tester.pumpAndSettle();
        expect(
          c.requests.any(
            (r) =>
                r.path == '${root}92/search/' &&
                r.method == 'POST' &&
                r.data?['query'] == 'список',
          ),
          isTrue,
        );
        expect(c.requests.any((r) => r.path.contains('%D1')), isFalse);
        expect(tester.takeException(), isNull);
        c.changeOrg();
        await tester.pumpAndSettle();
        expect(find.text('Личный диалог недоступен.'), findsOneWidget);
        expect(find.text('Проверили список'), findsNothing);
        await tester.pumpWidget(const SizedBox.shrink());
        await tester.pumpAndSettle();
        c.dispose();
      },
    );
  }
  testWidgets('Group chat works with server without private chat capability', (
    tester,
  ) async {
    final c = _Controller(enabled: false);
    await tester.pumpWidget(MaterialApp(home: ChatPage(controller: c)));
    await tester.pumpAndSettle();
    expect(find.text('Чат'), findsOneWidget);
    expect(find.byKey(const Key('chat-private-inbox')), findsNothing);
    expect(c.requests.where((r) => r.path.contains('chat-private')), isEmpty);
    await tester.pumpWidget(const SizedBox.shrink());
    await tester.pumpAndSettle();
    c.dispose();
  });
}
