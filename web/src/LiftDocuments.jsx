import {useLiveRefresh} from './liveRefresh';
import React, {useEffect, useRef, useState} from 'react';
import {flushSync} from 'react-dom';
import {CalendarDays, FileText} from 'lucide-react';
import {api} from './api';
import {Field} from './components';
import Documentation from './Documentation';
import {documentDownloadUrl} from './MediaViewer';

export function entranceLabel(lift) {
  const entrance = lift.entrance?.trim();
  if (lift.entrance_kind==='LIFT') return entrance ? (/^лифт/i.test(entrance)?entrance:'Лифт №'+entrance) : 'Номер лифта не указан';
  if (!entrance) return 'Подъезд не указан';
  return /^подъезд/i.test(entrance) ? entrance : 'Подъезд '+entrance;
}

function dateLabel(date) {
  return date ? date.split('-').reverse().join('.') : 'Не назначена';
}

export function LiftInspections({lift, user, onDateChanged}) {
  const [inspection, setInspection] = useState(null);
  const [loadError, setLoadError] = useState('');
  const [saveError, setSaveError] = useState('');
  const [draft, setDraft] = useState(null);
  const dateInput = useRef(null);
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

  function editDate() {
    setSaveError('');
    flushSync(() => setDraft(inspection.date ?? ''));
    const input = dateInput.current;
    input?.focus();
    try { input?.showPicker?.(); } catch { /* The focused native input remains usable. */ }
  }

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

  const editing = canEdit && draft !== null;
  return <section className="lift-inspection">
    <div className="lift-inspection-address"><h3>{lift.address}</h3><p>{entranceLabel(lift)}</p></div>
    <div className="lift-inspection-panel">
      <div className="lift-inspection-summary" role="status">
        <CalendarDays size={28} aria-hidden="true" />
        <div><p>Следующая дата</p><strong>{dateLabel(inspection.date)}</strong></div>
      </div>
      {canEdit && !editing && <button className="primary lift-inspection-edit" type="button" onClick={editDate}>
        {inspection.date ? 'Изменить дату' : 'Назначить дату'}
      </button>}
      {editing && <form className="lift-inspection-form" onSubmit={event => {
        event.preventDefault();
        saveDate(draft);
      }}>
        <Field label="Дата следующего освидетельствования">
          <input ref={dateInput} type="date" required min={today} value={draft} disabled={saving}
            onChange={event => setDraft(event.target.value)} />
        </Field>
        <div className="actions">
          <button type="submit" className="primary" disabled={saving || !draft || draft === inspection.date}>Сохранить дату</button>
          <button type="button" disabled={saving} onClick={() => {setDraft(null);setSaveError('');}}>Отмена</button>
          {inspection.date && <button type="button" disabled={saving} onClick={() => saveDate(null)}>Снять дату</button>}
        </div>
      </form>}
      {saveError && <p role="alert" className="error">{saveError}</p>}
    </div>
    <section className="lift-inspection-panel" aria-label="Акты освидетельствования">
      <div className="lift-inspection-acts-title"><FileText size={22} aria-hidden="true" /><h3>Акты освидетельствования</h3></div>
      {inspection.acts.map(row => <div className="list-row" key={row.id}>
        <a data-file-kind={row.is_pdf === false ? undefined : 'pdf'}
          href={row.is_pdf === false ? documentDownloadUrl(row.url) : row.url}
          download={row.is_pdf === false} target="_blank" rel="noreferrer"><FileText size={16}/> {row.title}</a>
      </div>)}
      {!inspection.acts.length && <p className="lift-inspection-empty">Актов пока нет</p>}
    </section>
  </section>;
}

export default function LiftDocuments({user,lifts,data}) {
 return <Documentation user={user} data={data||{elevators:lifts,buildings:[]}} legal/>;
}
