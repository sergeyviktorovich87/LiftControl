import React from 'react';
import {Bell, CalendarDays, Smartphone} from 'lucide-react';

const workers = [
  ['push-worker', 'Пуши PWA', Bell],
  ['native-push-worker', 'Пуши Android', Smartphone],
  ['inspection-reminder-worker', 'Напоминания об освидетельствовании', CalendarDays],
];

const states = {
  running: ['Работает', 'good'],
  disabled: ['Не настроена', 'neutral'],
  stopped: ['Остановлена', 'error'],
  missing: ['Контейнер отсутствует', 'error'],
  starting: ['Запускается', 'warning'],
  restarting: ['Перезапускается', 'warning'],
  unhealthy: ['Проверка не пройдена', 'error'],
  paused: ['Приостановлена', 'warning'],
  image_mismatch: ['Версия службы отличается от API', 'warning'],
  error: ['Ошибка проверки', 'error'],
};

export default function WorkerStatus({report, installing}) {
  const formatTime = updated => new Date(updated * 1000)
    .toLocaleTimeString('ru-RU', {hour: '2-digit', minute: '2-digit'});
  return <section className="update-panel worker-panel" aria-label="Службы уведомлений">
    <h3>Службы уведомлений</h3>
    {installing ? <p>Проверка возобновится после обновления.</p> :
      !report || report.stale ? <p>Свежих данных о службах пока нет.</p> :
        <>
          <ul className="worker-list" role="list">
            {workers.map(([name, label, Icon]) => {
              const worker = report.workers?.[name];
              const [stateLabel, tone] = states[worker?.state] ?? ['Нет данных', 'neutral'];
              const exit = worker?.state === 'stopped' && worker.exit_code;
              return <li key={name}>
                <Icon size={20} aria-hidden="true" />
                <div>
                  <span>{label}</span>
                  {worker?.oom ? <small>Нехватка памяти</small> : exit ? <small>Код {exit}</small> : null}
                </div>
                <span className="worker-status" data-tone={tone}>{stateLabel}</span>
              </li>;
            })}
          </ul>
          <small className="worker-checked">Проверено в {formatTime(report.updated)}</small>
        </>}
  </section>;
}
