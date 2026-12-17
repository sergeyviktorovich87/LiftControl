import 'dart:async';

import 'package:flutter/material.dart';
import 'package:image_picker/image_picker.dart';

import '../core/api.dart';
import '../core/controller.dart';
import 'common.dart';
import 'media_widgets.dart';

String privateChatPath(bool commissioning) =>
    commissioning ? 'commissioning/chat-private/' : 'chat-private/';

String chatOrganization(LiftController c, int org) {
  for (final item in c.organizations) {
    if (item['id'] == org) return text(item, 'name', 'Организация');
  }
  return c.organization == org
      ? text(c.me, 'organization', 'Организация')
      : 'Организация';
}

String _scopeName(bool commissioning) =>
    commissioning ? 'Пусконаладка' : 'Эксплуатация';

String _roleLabel(Json user) => switch (user['role']) {
  'ADMIN' => 'Администратор',
  'DIRECTOR' => 'Руководитель',
  'DISPATCHER' => 'Диспетчер',
  'MECHANIC' => 'Механик',
  'ADJUSTER' => 'Наладчик',
  _ => '',
};

Json? _map(dynamic value) => value is Map ? Json.from(value) : null;

Widget _avatar(BuildContext context, Json person) {
  final name = text(person, 'name', '').trim();
  final colors = Theme.of(context).colorScheme;
  return CircleAvatar(
    backgroundColor: colors.primaryContainer,
    foregroundColor: colors.onPrimaryContainer,
    child: name.isEmpty
        ? const Icon(Icons.person_outline)
        : Text(name.characters.first.toUpperCase()),
  );
}

String _stamp(dynamic value) {
  final time = DateTime.tryParse('$value')?.toLocal();
  if (time == null) return '';
  final h = '${time.hour}'.padLeft(2, '0');
  final m = '${time.minute}'.padLeft(2, '0');
  final now = DateTime.now();
  return now.year == time.year && now.month == time.month && now.day == time.day
      ? '$h:$m'
      : '${time.day}.${time.month}.${time.year} $h:$m';
}

Future<Json?> showChatParticipants({
  required BuildContext context,
  required LiftController controller,
  required int organization,
  required String endpoint,
  required bool commissioning,
  bool pick = false,
  bool personal = false,
}) => showModalBottomSheet<Json>(
  context: context,
  useSafeArea: true,
  isScrollControlled: true,
  showDragHandle: true,
  builder: (_) => _ParticipantSheet(
    controller: controller,
    organization: organization,
    endpoint: endpoint,
    commissioning: commissioning,
    pick: pick,
    personal: personal,
  ),
);

class _ParticipantSheet extends StatefulWidget {
  const _ParticipantSheet({
    required this.controller,
    required this.organization,
    required this.endpoint,
    required this.commissioning,
    required this.pick,
    required this.personal,
  });
  final LiftController controller;
  final int organization;
  final String endpoint;
  final bool commissioning, pick, personal;

  @override
  State<_ParticipantSheet> createState() => _ParticipantSheetState();
}

class _ParticipantSheetState extends State<_ParticipantSheet> {
  late Future<dynamic> _load;
  late final Object? _session;
  String _query = '';

  @override
  void initState() {
    super.initState();
    _session = widget.controller.session?['token'];
    _load = _request();
  }

  Future<dynamic> _request() => widget.controller.request(
    widget.endpoint,
    expectedOrganization: widget.organization,
  );

  @override
  Widget build(BuildContext context) => AnimatedBuilder(
    animation: widget.controller,
    builder: (context, _) {
      final c = widget.controller;
      final scopeOk =
          c.loggedIn &&
          c.organization == widget.organization &&
          c.session?['token'] == _session &&
          c.me['private_chat_api'] == 1;
      return SafeArea(
        top: false,
        child: SizedBox(
          height: MediaQuery.sizeOf(context).height * .62,
          child: !scopeOk
              ? const Center(
                  child: Text('Доступ изменился. Откройте чат заново.'),
                )
              : Column(
                  children: [
                    ListTile(
                      title: Text(
                        widget.pick ? 'Новый диалог' : 'Участники',
                        style: Theme.of(context).textTheme.titleLarge,
                      ),
                      subtitle: Text(
                        '${chatOrganization(c, widget.organization)} · '
                        '${_scopeName(widget.commissioning)}',
                      ),
                      trailing: IconButton(
                        tooltip: 'Закрыть',
                        icon: const Icon(Icons.close),
                        onPressed: () => Navigator.pop(context),
                      ),
                    ),
                    if (!widget.pick)
                      Padding(
                        padding: const EdgeInsets.symmetric(horizontal: 16),
                        child: Align(
                          alignment: AlignmentDirectional.centerStart,
                          child: Text(
                            widget.personal
                                ? 'Участники личного диалога'
                                : 'Сотрудники с доступом',
                            style: Theme.of(context).textTheme.bodySmall,
                          ),
                        ),
                      ),
                    if (widget.pick)
                      Padding(
                        padding: const EdgeInsets.fromLTRB(16, 0, 16, 8),
                        child: TextField(
                          decoration: const InputDecoration(
                            hintText: 'Найти сотрудника',
                            prefixIcon: Icon(Icons.search),
                          ),
                          onChanged: (v) =>
                              setState(() => _query = v.trim().toLowerCase()),
                        ),
                      ),
                    Expanded(
                      child: FutureBuilder<dynamic>(
                        future: _load,
                        builder: (context, state) {
                          if (state.connectionState != ConnectionState.done) {
                            return const Center(
                              child: CircularProgressIndicator(),
                            );
                          }
                          if (state.hasError) {
                            return Center(
                              child: TextButton(
                                onPressed: () =>
                                    setState(() => _load = _request()),
                                child: const Text(
                                  'Не удалось загрузить. Повторить',
                                ),
                              ),
                            );
                          }
                          final participants = records(
                            _map(state.data)?['participants'] ?? [],
                          );
                          final rows = [
                            for (final user in participants)
                              if (!widget.pick ||
                                  (user['id'] != c.me['id'] &&
                                      text(
                                        user,
                                        'name',
                                        '',
                                      ).toLowerCase().contains(_query)))
                                user,
                          ];
                          if (rows.isEmpty) {
                            return const Center(
                              child: Text('Никого не найдено'),
                            );
                          }
                          return ListView.builder(
                            itemCount: rows.length,
                            itemBuilder: (_, index) {
                              final user = rows[index];
                              final role = _roleLabel(user);
                              final own = user['id'] == c.me['id'];
                              return ListTile(
                                leading: _avatar(context, user),
                                title: Text(
                                  text(user, 'name') + (own ? ' (вы)' : ''),
                                  maxLines: 2,
                                  overflow: TextOverflow.ellipsis,
                                ),
                                subtitle: role.isEmpty ? null : Text(role),
                                trailing: widget.pick
                                    ? const Icon(Icons.chevron_right)
                                    : null,
                                onTap: widget.pick
                                    ? () => Navigator.pop(context, user)
                                    : null,
                              );
                            },
                          );
                        },
                      ),
                    ),
                  ],
                ),
        ),
      );
    },
  );
}

class PrivateChatInboxPage extends StatefulWidget {
  const PrivateChatInboxPage({
    super.key,
    required this.controller,
    required this.commissioning,
    required this.organization,
  });
  final LiftController controller;
  final bool commissioning;
  final int organization;

  @override
  State<PrivateChatInboxPage> createState() => _PrivateChatInboxPageState();
}

class _PrivateChatInboxPageState extends State<PrivateChatInboxPage> {
  LiftController get c => widget.controller;
  String get _path => privateChatPath(widget.commissioning);
  late final Object? _session;
  bool get _inScope =>
      c.loggedIn &&
      c.organization == widget.organization &&
      c.session?['token'] == _session &&
      c.me['private_chat_api'] == 1 &&
      (!widget.commissioning || c.me['can_commissioning'] == true);
  List<Json> _rows = [];
  Timer? _poll;
  bool _loading = false, _first = true, _failed = false, _opening = false;

  @override
  void initState() {
    super.initState();
    _session = c.session?['token'];
    unawaited(_load());
    _poll = Timer.periodic(const Duration(seconds: 8), (_) {
      if (mounted &&
          ModalRoute.of(context)?.isCurrent == true &&
          (WidgetsBinding.instance.lifecycleState ??
                  AppLifecycleState.resumed) ==
              AppLifecycleState.resumed) {
        unawaited(_load());
      }
    });
  }

  @override
  void dispose() {
    _poll?.cancel();
    super.dispose();
  }

  Future<void> _load() async {
    if (!mounted || !_inScope || _loading) return;
    _loading = true;
    try {
      final result = _map(
        await c.request(_path, expectedOrganization: widget.organization),
      );
      if (!mounted || !_inScope) return;
      setState(() {
        _rows = records(result?['dialogs'] ?? []);
        _failed = false;
      });
    } catch (e) {
      if (mounted && _inScope) {
        setState(() {
          if (e is ApiError && (e.status == 403 || e.status == 404)) _rows = [];
          _failed = true;
        });
      }
    } finally {
      _loading = false;
      if (mounted && _first) setState(() => _first = false);
    }
  }

  Future<void> _open(int id) async {
    if (!mounted || !_inScope) return;
    await Navigator.push<void>(
      context,
      MaterialPageRoute(
        builder: (_) => PrivateChatDialogPage(
          controller: c,
          commissioning: widget.commissioning,
          organization: widget.organization,
          dialog: id,
        ),
      ),
    );
    if (mounted) unawaited(_load());
  }

  Future<void> _newDialog() async {
    if (_opening || !_inScope) return;
    setState(() => _opening = true);
    try {
      final person = await showChatParticipants(
        context: context,
        controller: c,
        organization: widget.organization,
        endpoint: '${_path}participants/',
        commissioning: widget.commissioning,
        pick: true,
      );
      if (!mounted || !_inScope || person?['id'] is! int) return;
      final result = _map(
        await c.request(
          _path,
          method: 'POST',
          expectedOrganization: widget.organization,
          data: {'user_id': person!['id']},
        ),
      );
      final id = _map(result?['dialog'])?['id'];
      if (id is int && mounted && _inScope) await _open(id);
    } catch (e) {
      if (mounted && _inScope) showError(context, e);
    } finally {
      if (mounted) setState(() => _opening = false);
    }
  }

  @override
  Widget build(BuildContext context) => AnimatedBuilder(
    animation: c,
    builder: (context, _) => Scaffold(
      appBar: AppBar(
        title: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text('Личные'),
            Text(
              '${chatOrganization(c, widget.organization)} · ${_scopeName(widget.commissioning)}',
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: Theme.of(context).textTheme.bodySmall,
            ),
          ],
        ),
        actions: [
          IconButton(
            tooltip: 'Новый диалог',
            onPressed: _inScope && c.canWrite && !_opening ? _newDialog : null,
            icon: const Icon(Icons.add_comment_outlined),
          ),
        ],
      ),
      body: SafeArea(
        child: !_inScope
            ? const Center(
                child: Text('Доступ изменился. Откройте чат заново.'),
              )
            : _first
            ? const Center(child: CircularProgressIndicator())
            : _rows.isEmpty
            ? Center(
                child: _failed
                    ? TextButton(
                        onPressed: _load,
                        child: const Text('Не удалось загрузить. Повторить'),
                      )
                    : const Text('Личных диалогов пока нет'),
              )
            : RefreshIndicator(
                onRefresh: _load,
                child: ListView.builder(
                  physics: const AlwaysScrollableScrollPhysics(),
                  itemCount: _rows.length,
                  itemBuilder: (_, index) {
                    final row = _rows[index];
                    final person =
                        _map(row['participant']) ?? <String, dynamic>{};
                    final last = _map(row['last_message']);
                    final unread = row['unread'] as int? ?? 0;
                    return ListTile(
                      onTap: row['id'] is int
                          ? () => _open(row['id'] as int)
                          : null,
                      leading: _avatar(context, person),
                      title: Text(
                        text(person, 'name'),
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                      ),
                      subtitle: Text(
                        last == null
                            ? 'Сообщений пока нет'
                            : last['has_attachments'] == true
                            ? 'Есть вложение'
                            : 'Личное сообщение',
                      ),
                      trailing: Column(
                        mainAxisSize: MainAxisSize.min,
                        crossAxisAlignment: CrossAxisAlignment.end,
                        children: [
                          if (last != null)
                            Text(
                              _stamp(last['created_at']),
                              style: Theme.of(context).textTheme.labelSmall,
                            ),
                          if (unread > 0)
                            Chip(
                              label: Text('$unread'),
                              visualDensity: VisualDensity.compact,
                              padding: EdgeInsets.zero,
                              materialTapTargetSize:
                                  MaterialTapTargetSize.shrinkWrap,
                            ),
                        ],
                      ),
                    );
                  },
                ),
              ),
      ),
    ),
  );
}

class PrivateChatDialogPage extends StatefulWidget {
  const PrivateChatDialogPage({
    super.key,
    required this.controller,
    required this.commissioning,
    required this.organization,
    required this.dialog,
  });
  final LiftController controller;
  final bool commissioning;
  final int organization, dialog;

  @override
  State<PrivateChatDialogPage> createState() => _PrivateChatDialogPageState();
}

class _PrivateChatDialogPageState extends State<PrivateChatDialogPage> {
  final _input = TextEditingController();
  final _scroll = ScrollController();
  final _files = <XFile>[];
  final _byId = <int, Json>{};
  final _searchHits = <int, Json>{};
  Map<int, Json> get _currentRows => _query.isEmpty ? _byId : _searchHits;
  late final Object? _session;
  Json? _peer;
  Timer? _poll, _searchDelay;
  int? _next, _nextSearch, _confirmedThrough;
  bool _loadedLatest = false, _catchingUp = false;
  int _readThrough = 0, _revision = 0;
  bool _first = true, _busy = false, _readBusy = false;
  bool _loading = false, _search = false, _blocked = false, _failed = false;
  String _query = '';
  String? _clientId;

  LiftController get c => widget.controller;
  String get _path =>
      '${privateChatPath(widget.commissioning)}${widget.dialog}/';
  bool get _inScope =>
      c.loggedIn &&
      c.organization == widget.organization &&
      c.session?['token'] == _session &&
      c.me['private_chat_api'] == 1 &&
      (!widget.commissioning || c.me['can_commissioning'] == true);
  bool get _visible =>
      mounted &&
      ModalRoute.of(context)?.isCurrent == true &&
      (WidgetsBinding.instance.lifecycleState ?? AppLifecycleState.resumed) ==
          AppLifecycleState.resumed;

  @override
  void initState() {
    super.initState();
    _session = c.session?['token'];
    _scroll.addListener(_scheduleRead);
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) unawaited(_reload());
    });
    _poll = Timer.periodic(const Duration(seconds: 8), (_) {
      if (_visible && !_search && !_blocked) unawaited(_reload());
    });
  }

  @override
  void dispose() {
    _poll?.cancel();
    _searchDelay?.cancel();
    _input.dispose();
    _scroll.dispose();
    super.dispose();
  }

  Future<Json?> _messages({int? before, int? after}) async => _map(
    await c.request(
      Uri(
        path: '${_path}messages/',
        queryParameters: {
          if (before != null) 'before': '$before',
          if (after != null) 'after': '$after',
        },
      ).toString(),
      expectedOrganization: widget.organization,
    ),
  );

  void _mergeRows(Map<int, Json> target, Json? response) {
    for (final item in records(response?['messages'] ?? [])) {
      final id = item['id'];
      if (id is int) target[id] = item;
    }
  }

  Future<void> _reload({bool older = false}) async {
    final query = _query;
    final before = older ? (query.isEmpty ? _next : _nextSearch) : null;
    if (!mounted ||
        !_inScope ||
        _loading ||
        _blocked ||
        (older && before == null)) {
      return;
    }
    _loading = true;
    final revision = _revision;
    bool valid() => mounted && _inScope && revision == _revision;
    try {
      if (_peer == null) {
        final response = _map(
          await c.request(_path, expectedOrganization: widget.organization),
        );
        if (!valid()) return;
        _peer = _map(_map(response?['dialog'])?['participant']);
      }
      if (query.isNotEmpty) {
        final result = _map(
          await c.request(
            '${_path}search/',
            method: 'POST',
            expectedOrganization: widget.organization,
            data: {'query': query, 'before': ?before},
          ),
        );
        if (!valid()) return;
        setState(() {
          _nextSearch = result?['next_before'] as int?;
          _mergeRows(_searchHits, result);
          _first = false;
          _failed = false;
        });
      } else if (older) {
        final result = await _messages(before: before);
        if (!valid()) return;
        setState(() {
          _next = result?['next_before'] as int?;
          _mergeRows(_byId, result);
          _first = false;
          _failed = false;
        });
      } else {
        _catchingUp = true;
        final newest = <int, Json>{};
        final previous = _confirmedThrough;
        var cursor = previous;
        int? nextEarlier = _next;
        var complete = true;
        if (previous == null) {
          var result = await _messages();
          if (!valid()) return;
          _mergeRows(newest, result);
          nextEarlier = result?['next_before'] as int?;
          // An already-open empty dialog has no positive cursor the API can
          // accept. Backfill all of its new history before marking anything.
          while (_loadedLatest && nextEarlier != null) {
            final earlier = nextEarlier;
            result = await _messages(before: earlier);
            if (!valid()) return;
            _mergeRows(newest, result);
            nextEarlier = result?['next_before'] as int?;
            if (nextEarlier != null && nextEarlier >= earlier) {
              throw const ApiError('Не удалось продолжить загрузку сообщений.');
            }
          }
        } else {
          // Follow ascending pages from the guaranteed cursor. A locally
          // echoed send must not advance this cursor or cover a remote gap.
          for (var page = 0; page < 8; page++) {
            final result = await _messages(after: cursor);
            if (!valid()) return;
            _mergeRows(newest, result);
            final next = result?['next_after'] as int?;
            complete = next == null;
            if (next == null) break;
            if (next <= cursor!) {
              throw const ApiError('Не удалось продолжить загрузку сообщений.');
            }
            cursor = next;
          }
        }
        // Read receipts of older own messages can change without a new row.
        // Refresh from the oldest pending own receipt, one page per poll.
        final actor = c.me['id'];
        final pending =
            _byId.entries
                .where(
                  (e) =>
                      previous != null &&
                      e.key <= previous &&
                      e.value['author'] == actor &&
                      e.value['read_at'] == null,
                )
                .map((e) => e.key)
                .toList()
              ..sort();
        if (pending.isNotEmpty && complete) {
          final first = pending.first;
          Json? receipts;
          try {
            receipts = first == 1
                ? await _messages(before: 2)
                : await _messages(after: first - 1);
          } on ApiError catch (e) {
            if (e.status == 401 || e.status == 403 || e.status == 404) rethrow;
          }
          if (!valid()) return;
          for (final row in records(receipts?['messages'] ?? [])) {
            final id = row['id'];
            if (id is int &&
                id <= previous! &&
                _byId.containsKey(id) &&
                !newest.containsKey(id)) {
              newest[id] = row;
            }
          }
        }
        for (final id in newest.keys) {
          if (cursor == null || id > cursor) cursor = id;
        }
        setState(() {
          _next = nextEarlier;
          _byId.addAll(newest);
          _confirmedThrough = cursor;
          _loadedLatest = true;
          _catchingUp = !complete;
          _first = false;
          _failed = false;
        });
      }
      WidgetsBinding.instance.addPostFrameCallback((_) => _scheduleRead());
    } catch (e) {
      if (valid()) {
        setState(() {
          _first = false;
          _failed = true;
          if (e is ApiError && (e.status == 403 || e.status == 404)) {
            _blocked = true;
            _byId.clear();
            _searchHits.clear();
            _peer = null;
            _files.clear();
            _input.clear();
          }
        });
      }
    } finally {
      _loading = false;
      if (mounted &&
          _inScope &&
          revision != _revision &&
          _searchDelay?.isActive != true) {
        unawaited(_reload());
      }
    }
  }

  void _scheduleRead() {
    if (!_visible ||
        !_inScope ||
        !c.canWrite ||
        _search ||
        _catchingUp ||
        _readBusy ||
        !_scroll.hasClients ||
        _scroll.offset > 60) {
      return;
    }
    final confirmed = _confirmedThrough;
    if (confirmed == null) return;
    var through = _readThrough;
    for (final item in _byId.entries) {
      if (item.key <= confirmed &&
          item.key > through &&
          item.value['author'] != c.me['id']) {
        through = item.key;
      }
    }
    if (through > _readThrough) unawaited(_markRead(through));
  }

  Future<void> _markRead(int through) async {
    _readBusy = true;
    try {
      await c.request(
        '${_path}read/',
        method: 'POST',
        data: {'through': through},
        expectedOrganization: widget.organization,
      );
      if (mounted && _inScope) _readThrough = through;
    } catch (_) {
      // Retry from the next successful load, without moving the local cursor.
    } finally {
      _readBusy = false;
    }
  }

  void _setQuery(String value) {
    _searchDelay?.cancel();
    final query = value.trim();
    if (query == _query) return;
    setState(() {
      _query = query;
      _revision++;
      _searchHits.clear();
      _nextSearch = null;
      _first = true;
      _failed = false;
    });
    _searchDelay = Timer(
      const Duration(milliseconds: 300),
      () => unawaited(_reload()),
    );
  }

  Future<void> _pick() async {
    if (_busy || !_inScope || !c.canWrite) return;
    final option = await showModalBottomSheet<String>(
      context: context,
      useSafeArea: true,
      builder: (context) => SafeArea(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            for (final item in [
              ('images', 'Фото из галереи', Icons.photo_library_outlined),
              ('camera', 'Сделать фото', Icons.photo_camera_outlined),
              ('video', 'Видео из галереи', Icons.video_library_outlined),
            ])
              ListTile(
                leading: Icon(item.$3),
                title: Text(item.$2),
                onTap: () => Navigator.pop(context, item.$1),
              ),
          ],
        ),
      ),
    );
    if (option == null || !mounted || !_inScope || _busy) return;
    setState(() => _busy = true);
    try {
      final picker = ImagePicker();
      List<XFile> next;
      if (option == 'images') {
        next = await picker.pickMultiImage(
          maxWidth: 1920,
          maxHeight: 1920,
          imageQuality: 78,
        );
      } else {
        final file = option == 'camera'
            ? await picker.pickImage(
                source: ImageSource.camera,
                maxWidth: 1920,
                maxHeight: 1920,
                imageQuality: 78,
              )
            : await picker.pickVideo(source: ImageSource.gallery);
        next = [?file];
      }
      if (_files.length + next.length > maxMultipartFiles) {
        throw const ApiError('Слишком много вложений на сообщение.');
      }
      for (final file in next) {
        if (await file.length() > maxFileBytes) {
          throw const ApiError('Размер вложения должен быть до 100 МБ.');
        }
      }
      if (mounted && _inScope && next.isNotEmpty) {
        setState(() {
          _files.addAll(next);
          _clientId = null;
        });
      }
    } catch (e) {
      if (mounted && _inScope) showError(context, e);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _send() async {
    final body = _input.text.trim();
    if (_busy ||
        _blocked ||
        !_inScope ||
        _peer == null ||
        !c.canWrite ||
        (body.isEmpty && _files.isEmpty)) {
      return;
    }
    final clientId = _clientId ??= c.newOperationId();
    setState(() => _busy = true);
    try {
      dynamic result;
      if (_files.isEmpty) {
        result = await c.request(
          '${_path}messages/',
          method: 'POST',
          data: {
            'body': body,
            'client_id': clientId,
            'expected_sender': c.me['id'],
          },
          expectedOrganization: widget.organization,
        );
      } else {
        final files = [
          for (final file in _files)
            (bytes: await file.readAsBytes(), name: file.name),
        ];
        if (!mounted || !_inScope) return;
        result = await c.uploadMedia(
          '${_path}messages/',
          files,
          widget.organization,
          fields: {
            'body': body,
            'client_id': clientId,
            'expected_sender': '${c.me['id']}',
          },
        );
      }
      if (!mounted || !_inScope) return;
      final row = _map(_map(result)?['message']);
      final id = row?['id'];
      setState(() {
        _input.clear();
        _files.clear();
        _clientId = null;
        if (id is int && row != null && _query.isEmpty) _byId[id] = row;
      });
      if (_scroll.hasClients && _query.isEmpty) _scroll.jumpTo(0);
      if (_query.isEmpty) unawaited(_reload());
    } catch (e) {
      // Keep input and client ID unchanged until success or an explicit edit.
      if (mounted && _inScope) showError(context, e);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Widget _bubble(BuildContext context, Json row) {
    final colors = Theme.of(context).colorScheme;
    final own = row['author'] == c.me['id'];
    final body = text(row, 'body', '');
    return Align(
      alignment: own
          ? AlignmentDirectional.centerEnd
          : AlignmentDirectional.centerStart,
      child: Container(
        constraints: BoxConstraints(
          maxWidth: MediaQuery.sizeOf(context).width * .84,
        ),
        margin: const EdgeInsets.only(bottom: 8),
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
        decoration: BoxDecoration(
          color: own ? colors.primaryContainer : colors.surfaceContainerHigh,
          borderRadius: BorderRadius.circular(14),
        ),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.end,
          children: [
            if (body.isNotEmpty)
              Align(
                widthFactor: 1,
                alignment: AlignmentDirectional.centerStart,
                child: SelectableText(
                  body,
                  style: TextStyle(
                    color: own ? colors.onPrimaryContainer : colors.onSurface,
                    height: 1.35,
                  ),
                ),
              ),
            for (final file in records(row['attachments'] ?? []))
              if (text(file, 'mime', '').startsWith('image/') ||
                  text(file, 'mime', '').startsWith('video/'))
                PrivateMedia(
                  key: ValueKey(file['id']),
                  controller: c,
                  organization: widget.organization,
                  attachment: {...file, 'content_type': file['mime']},
                  cacheDownload: false,
                )
              else
                Text(
                  text(file, 'name', 'Вложение'),
                  style: Theme.of(context).textTheme.bodySmall,
                ),
            const SizedBox(height: 4),
            Wrap(
              crossAxisAlignment: WrapCrossAlignment.center,
              spacing: 5,
              children: [
                Text(
                  _stamp(row['created_at']),
                  style: TextStyle(
                    fontSize: 11,
                    color: own
                        ? colors.onPrimaryContainer
                        : colors.onSurfaceVariant,
                  ),
                ),
                if (own)
                  Text(
                    row['read_at'] == null ? 'Отправлено' : 'Прочитано',
                    style: TextStyle(
                      fontSize: 11,
                      color: colors.onPrimaryContainer,
                    ),
                  ),
              ],
            ),
          ],
        ),
      ),
    );
  }

  Widget _composer(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    final ready = _inScope && c.canWrite && !_busy && _peer != null;
    return Material(
      color: colors.surface,
      child: Padding(
        padding: const EdgeInsets.fromLTRB(8, 4, 8, 8),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            if (!c.canWrite) const Text('Для отправки нужна связь с сервером'),
            if (_files.isNotEmpty)
              SingleChildScrollView(
                scrollDirection: Axis.horizontal,
                child: Row(
                  children: [
                    for (final file in _files)
                      Padding(
                        padding: const EdgeInsets.symmetric(horizontal: 2),
                        child: InputChip(
                          label: SizedBox(
                            width: 136,
                            child: Text(
                              file.name,
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                            ),
                          ),
                          onDeleted: _busy
                              ? null
                              : () => setState(() {
                                  _files.remove(file);
                                  _clientId = null;
                                }),
                        ),
                      ),
                  ],
                ),
              ),
            Row(
              crossAxisAlignment: CrossAxisAlignment.end,
              children: [
                IconButton(
                  tooltip: 'Прикрепить',
                  onPressed: ready ? _pick : null,
                  icon: const Icon(Icons.attach_file),
                ),
                Expanded(
                  child: TextField(
                    key: const Key('private-chat-input'),
                    controller: _input,
                    enabled: !_busy,
                    minLines: 1,
                    maxLines: 4,
                    maxLength: 4000,
                    onChanged: (_) => setState(() => _clientId = null),
                    decoration: InputDecoration(
                      hintText: 'Личное сообщение',
                      counterText: '',
                      isDense: true,
                      contentPadding: const EdgeInsets.symmetric(
                        horizontal: 14,
                        vertical: 13,
                      ),
                      filled: true,
                      fillColor: colors.surfaceContainerHigh,
                      border: OutlineInputBorder(
                        borderSide: BorderSide.none,
                        borderRadius: BorderRadius.circular(22),
                      ),
                    ),
                  ),
                ),
                const SizedBox(width: 6),
                IconButton.filled(
                  tooltip: 'Отправить',
                  onPressed:
                      ready &&
                          (_input.text.trim().isNotEmpty || _files.isNotEmpty)
                      ? _send
                      : null,
                  icon: _busy
                      ? const SizedBox.square(
                          dimension: 16,
                          child: CircularProgressIndicator(strokeWidth: 2),
                        )
                      : const Icon(Icons.send_rounded),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) => AnimatedBuilder(
    animation: c,
    builder: (context, _) {
      final accessible = _inScope && !_blocked;
      final ids = _currentRows.keys.toList()..sort((a, b) => b.compareTo(a));
      final hasOlder = (_query.isEmpty ? _next : _nextSearch) != null;
      final colors = Theme.of(context).colorScheme;
      return Scaffold(
        appBar: AppBar(
          titleSpacing: 0,
          toolbarHeight: 66,
          title: Row(
            children: [
              if (accessible && _peer != null) ...[
                _avatar(context, _peer!),
                const SizedBox(width: 8),
              ],
              Expanded(
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      accessible
                          ? text(_peer ?? {}, 'name', 'Личный диалог')
                          : 'Личный диалог',
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: const TextStyle(
                        fontSize: 18,
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                    InkWell(
                      onTap: accessible && _peer != null
                          ? () => unawaited(
                              showChatParticipants(
                                context: context,
                                controller: c,
                                organization: widget.organization,
                                endpoint: _path,
                                commissioning: widget.commissioning,
                                personal: true,
                              ),
                            )
                          : null,
                      child: Text(
                        'Личный · ${chatOrganization(c, widget.organization)} · '
                        '${_scopeName(widget.commissioning)}',
                        maxLines: 2,
                        overflow: TextOverflow.ellipsis,
                        style: TextStyle(fontSize: 12, color: colors.primary),
                      ),
                    ),
                  ],
                ),
              ),
            ],
          ),
          actions: [
            IconButton(
              tooltip: _search ? 'Закрыть поиск' : 'Поиск в диалоге',
              onPressed: accessible && _peer != null
                  ? () {
                      setState(() => _search = !_search);
                      if (!_search) _setQuery('');
                    }
                  : null,
              icon: Icon(_search ? Icons.close : Icons.search),
            ),
          ],
        ),
        body: SafeArea(
          top: false,
          child: !accessible
              ? const Center(child: Text('Личный диалог недоступен.'))
              : Column(
                  children: [
                    if (_search)
                      Padding(
                        padding: const EdgeInsets.symmetric(
                          horizontal: 12,
                          vertical: 6,
                        ),
                        child: TextField(
                          autofocus: true,
                          onChanged: _setQuery,
                          maxLength: 160,
                          decoration: const InputDecoration(
                            hintText: 'Поиск в диалоге',
                            prefixIcon: Icon(Icons.search),
                            counterText: '',
                          ),
                        ),
                      ),
                    if (_failed)
                      TextButton(
                        onPressed: _reload,
                        child: const Text('Нет связи. Повторить загрузку'),
                      ),
                    Expanded(
                      child: _first
                          ? const Center(child: CircularProgressIndicator())
                          : ids.isEmpty
                          ? Center(
                              child: Text(
                                _query.isEmpty
                                    ? 'Напишите первое сообщение'
                                    : 'Ничего не найдено',
                              ),
                            )
                          : ListView.builder(
                              controller: _scroll,
                              reverse: true,
                              padding: const EdgeInsets.symmetric(
                                horizontal: 12,
                                vertical: 8,
                              ),
                              itemCount: ids.length + (hasOlder ? 1 : 0),
                              itemBuilder: (_, index) => index == ids.length
                                  ? Center(
                                      child: TextButton(
                                        onPressed: () => _reload(older: true),
                                        child: const Text(
                                          'Загрузить предыдущие',
                                        ),
                                      ),
                                    )
                                  : _bubble(context, _currentRows[ids[index]]!),
                            ),
                    ),
                    if (!_search) _composer(context),
                  ],
                ),
        ),
      );
    },
  );
}
