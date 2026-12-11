import {useLiveRefresh} from './liveRefresh';
import React, {useEffect, useState} from 'react';
import {FileText} from 'lucide-react';
import {api} from './api';
import {Field} from './components';
import Documentation from './Documentation';

export function entranceLabel(lift) {
  const entrance = lift.entrance?.trim();
  if (lift.entrance_kind==='LIFT') return entrance ? (/^лифт/i.test(entrance)?entrance:'Лифт №'+entrance) : 'Номер лифта не указан';
  if (!entrance) return 'Подъезд не указан';
  return /^подъезд/i.test(entrance) ? entrance : 'Подъезд '+entrance;
}

function dateLabel(date) {
  return date ? date.split('-').reverse().join('.') : 'Не назначено';
}

export function LiftInspections({lift, user, onDateChanged}) {
  const [inspection, setInspection] = useState(null);
  const [loadError, setLoadError] = useState('');
  const [saveError, setSaveError] = useState('');
  const [draft, setDraft] = useState(null);
  const [saving, setSaving] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const path = 'lift-inspections/' + lift.id + '/';
  const organization = user.organization_id;
  const canEdit = user.can_manage_lift_documents && lift.active && !lift.deleted_at;
  const today = new Intl.DateTimeFormat('sv-SE', {timeZone: user.timezone}).format(new Date());

  async function load(signal) {
    const value = await api(path, {signal, organization});
    if (signal.aborted) return;
    setInspection(value);
    setLoadError('');
  }

  useEffect(() => {
    const abort = new AbortController();
    load(abort.signal).catch(error => {
      if (!abort.signal.aborted) setLoadError(error.message);
    });
    return () => abort.abort();
  }, [path, organization, attempt]);
  useLiveRefresh(load, organization + ':' + lift.id, !saving);

  async function saveDate(date) {
    setSaving(true);
    setSaveError('');
    try {
      const updated = await api(path, {method: 'PATCH', organization, body: {date}});
      setInspection(updated);
      setDraft(null);
      onDateChanged(lift.id, updated.date);
    } catch (error) {
      setSaveError(error.message);
    } finally {
      setSaving(false);
    }
  }

  if (loadError) return <section>
    <p role="alert" className="error">{loadError}</p>
    <button type="button" onClick={() => {setLoadError(''); setAttempt(value => value + 1);}}>Повторить</button>
  </section>;
  if (!inspection) return <p role="status">Загрузка актов…</p>;

  const date = draft ?? inspection.date ?? '';
  return <section>
    <p role="status">Следующее освидетельствование <strong>{dateLabel(inspection.date)}</strong></p>
    {canEdit && <form className="actions lift-inspection-form" onSubmit={event => {
      event.preventDefault();
      saveDate(date);
    }}>
      <Field label="Дата следующего освидетельствования">
        <input type="date" required min={today} value={date} disabled={saving}
          onChange={event => setDraft(event.target.value)} />
      </Field>
      <button type="submit" className="primary" disabled={saving || !date || date === inspection.date}>
        {inspection.date ? 'Сохранить дату' : 'Назначить дату'}
      </button>
      {inspection.date && <button type="button" disabled={saving} onClick={() => saveDate(null)}>Снять дату</button>}
    </form>}
    {saveError && <p role="alert" className="error">{saveError}</p>}
    {inspection.acts.map(row => <div className="list-row" key={row.id}>
      <a data-file-kind="pdf" href={row.url} target="_blank" rel="noreferrer"><FileText size={16}/> {row.title}</a>
    </div>)}
    {!inspection.acts.length && <p className="empty">Актов пока нет.</p>}
  </section>;
}

export default function LiftDocuments({user,lifts,data}) {
 return <Documentation user={user} data={data||{elevators:lifts,buildings:[]}} legal/>;
}
