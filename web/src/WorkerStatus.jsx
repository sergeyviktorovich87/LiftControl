import React from 'react';

const workers = {
  'push-worker': 'Пуши PWA',
  'native-push-worker': 'Пуши Android',
  'inspection-reminder-worker': 'Напоминания об освидетельствовании',
};

const states = {
  running: 'Работает',
  disabled: 'Не настроена',
  stopped: 'Остановлена',
  missing: 'Контейнер отсутствует',
  starting: 'Запускается',
  restarting: 'Перезапускается',
  unhealthy: 'Проверка не пройдена',
  paused: 'Приостановлена',
  image_mismatch: 'Версия службы отличается от API',
  error: 'Ошибка проверки',
};

export default function WorkerStatus({ report, installing }) {
  return <section aria-label="Службы уведомлений">
    <h3>Службы уведомлений</h3>
    {installing ? <p>Проверка возобновится после обновления.</p> :
      !report || report.stale ? <p>Свежих данных о службах пока нет.</p> :
      <>
        <ul>
          {Object.entries(workers).map(([name, label]) => {
            const worker = report.workers[name];
            const exit = worker.state === 'stopped' && worker.exit_code;
            return <li key={name}>
              {label} · <strong>{states[worker.state]}</strong>
              {worker.oom ? ' · нехватка памяти' : exit ? ` · код ${exit}` : ''}
            </li>;
          })}
        </ul>
        <small>Проверено в {new Date(report.updated * 1000).toLocaleTimeString('ru-RU')}</small>
      </>}
  </section>;
}
