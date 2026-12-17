import { useMemo, useState } from 'react'
import { analyzeNotes, exportPdf } from './api'
import type { ActionItem, MeetingNotes, Topic } from './types'
import { emptyMeeting } from './types'

const SAMPLE_NOTES = `Встреча по запуску пилота мобильного приложения, 14 мая 2026, 10:00-10:45.
Участники: Анна (продукт), Илья (разработка), Мария (дизайн), Олег (маркетинг).

Обсудили готовность MVP. Бэкенд почти готов, осталось подключить оплату. Дизайн финализирован, но нужно проверить контраст на экране профиля.
Решили запускать пилот 25 мая на группе из 50 пользователей. Маркетинг подготовит письмо для пилотной группы.
Риски: задержка интеграции оплаты может сдвинуть запуск. Открытый вопрос - какую аналитику подключаем на старте (Amplitude или своя).

Задачи:
- Илья подключит оплату до 20 мая.
- Мария поправит контраст на экране профиля до 16 мая.
- Олег подготовит письмо для пилотной группы до 22 мая.
- Анна решит вопрос по аналитике до 18 мая.`

function normalizeList(text: string): string[] {
  return text
    .split('\n')
    .map((s) => s.trim())
    .filter(Boolean)
}

function listToText(items: string[]): string {
  return items.join('\n')
}

function downloadBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  document.body.appendChild(a)
  a.click()
  a.remove()
  URL.revokeObjectURL(url)
}

function getFilenameFromNotes(data: MeetingNotes): string {
  const safe = (data.date || '').replace(/[^0-9\-_.]/g, '').slice(0, 20)
  const datePart = safe || new Date().toISOString().slice(0, 10)
  return `meeting-notes_${datePart}.pdf`
}

export default function App() {
  const [rawNotes, setRawNotes] = useState('')
  const [language, setLanguage] = useState<'ru' | 'en'>('ru')
  const [meeting, setMeeting] = useState<MeetingNotes>(emptyMeeting())
  const [hasResult, setHasResult] = useState(false)
  const [loadingAnalyze, setLoadingAnalyze] = useState(false)
  const [loadingExport, setLoadingExport] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [info, setInfo] = useState<string | null>(null)

  const participantsText = useMemo(() => meeting.participants.join(', '), [meeting.participants])

  const onAnalyze = async () => {
    setError(null)
    setInfo(null)
    const notes = rawNotes.trim()
    if (!notes) {
      setError('Вставьте заметки со встречи перед обработкой.')
      return
    }
    setLoadingAnalyze(true)
    try {
      const result = await analyzeNotes(notes, language)
      setMeeting({
        ...emptyMeeting(),
        ...result,
        participants: result.participants || [],
        summary: result.summary || [],
        topics: result.topics || [],
        decisions: result.decisions || [],
        action_items: result.action_items || [],
        risks_open_questions: result.risks_open_questions || [],
      })
      setHasResult(true)
      setInfo('Готово. Проверьте структуру, при необходимости отредактируйте и скачайте PDF.')
    } catch (e: unknown) {
      const msg = e instanceof Error ? e.message : 'Не удалось обработать заметки.'
      setError(msg)
    } finally {
      setLoadingAnalyze(false)
    }
  }

  const onExport = async () => {
    setError(null)
    setInfo(null)
    setLoadingExport(true)
    try {
      const blob = await exportPdf(meeting)
      downloadBlob(blob, getFilenameFromNotes(meeting))
      setInfo('PDF успешно сформирован и скачан.')
    } catch (e: unknown) {
      const msg = e instanceof Error ? e.message : 'Не удалось создать PDF.'
      setError(msg)
    } finally {
      setLoadingExport(false)
    }
  }

  const updateField = <K extends keyof MeetingNotes>(key: K, value: MeetingNotes[K]) => {
    setMeeting((prev) => ({ ...prev, [key]: value }))
  }

  const updateActionItem = (index: number, patch: Partial<ActionItem>) => {
    setMeeting((prev) => {
      const next = [...prev.action_items]
      next[index] = { ...next[index], ...patch }
      return { ...prev, action_items: next }
    })
  }

  const addActionItem = () => {
    setMeeting((prev) => ({
      ...prev,
      action_items: [...prev.action_items, { owner: '', task: '', due_date: '', status: 'Open' }],
    }))
  }

  const removeActionItem = (index: number) => {
    setMeeting((prev) => ({
      ...prev,
      action_items: prev.action_items.filter((_, i) => i !== index),
    }))
  }

  const updateTopic = (index: number, patch: Partial<Topic>) => {
    setMeeting((prev) => {
      const next = [...prev.topics]
      next[index] = { ...next[index], ...patch }
      return { ...prev, topics: next }
    })
  }

  const addTopic = () => {
    setMeeting((prev) => ({ ...prev, topics: [...prev.topics, { title: '', notes: '' }] }))
  }

  const removeTopic = (index: number) => {
    setMeeting((prev) => ({ ...prev, topics: prev.topics.filter((_, i) => i !== index) }))
  }

  const onLoadSample = () => {
    setRawNotes(SAMPLE_NOTES)
    setError(null)
    setInfo('Пример заметок загружен. Нажмите «Структурировать».')
  }

  const onFileUpload = async (file: File | null) => {
    if (!file) return
    try {
      const text = await file.text()
      setRawNotes(text)
      setError(null)
      setInfo(`Файл «${file.name}» загружен.`)
    } catch {
      setError('Не удалось прочитать файл.')
    }
  }

  return (
    <div className="app">
      <div className="bg-orb bg-orb-a" />
      <div className="bg-orb bg-orb-b" />
      <header className="topbar">
        <div className="brand">
          <div className="brand-mark">
            <svg width="22" height="22" viewBox="0 0 24 24" fill="none" aria-hidden="true">
              <path d="M7 3h7l5 5v11a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2Z" stroke="currentColor" strokeWidth="1.6"/>
              <path d="M14 3v4a1 1 0 0 0 1 1h4" stroke="currentColor" strokeWidth="1.6"/>
              <path d="M8.5 13h7M8.5 17h4.5" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round"/>
            </svg>
          </div>
          <div>
            <div className="brand-name">Meeting Notes → PDF</div>
            <div className="brand-tag">Структурируйте заметки со встреч с помощью ИИ</div>
          </div>
        </div>
        <div className="topbar-actions">
          <label className="lang-label" htmlFor="lang">Язык результата</label>
          <select id="lang" className="select" value={language} onChange={(e) => setLanguage(e.target.value as 'ru' | 'en')}>
            <option value="ru">Русский</option>
            <option value="en">English</option>
          </select>
        </div>
      </header>

      <main className="workspace">
        <section className="panel panel-input">
          <div className="panel-head">
            <div>
              <p className="panel-kicker">Шаг 1</p>
              <h2 className="panel-title">Исходные заметки</h2>
              <p className="panel-sub">Вставьте текст со встречи или загрузите .txt/.md файл.</p>
            </div>
            <div className="panel-head-actions">
              <label className="btn btn-ghost file-label">
                <input type="file" accept=".txt,.md,text/plain,text/markdown" onChange={(e) => onFileUpload(e.target.files?.[0] || null)} />
                Загрузить файл
              </label>
              <button type="button" className="btn btn-ghost" onClick={onLoadSample}>Пример</button>
            </div>
          </div>

          <textarea
            className="notes-input"
            placeholder="Например: Встреча по запуску проекта, 14 мая. Участники: Анна, Илья...&#10;&#10;Обсудили...&#10;Решили...&#10;Задачи: ..."
            value={rawNotes}
            onChange={(e) => setRawNotes(e.target.value)}
            spellCheck={false}
          />

          <div className="input-footer">
            <span className="char-count">{rawNotes.length.toLocaleString('ru-RU')} символов</span>
            <div className="input-footer-actions">
              <button type="button" className="btn btn-ghost" onClick={() => { setRawNotes(''); setError(null); setInfo(null); }}>Очистить</button>
              <button type="button" className="btn btn-primary" onClick={onAnalyze} disabled={loadingAnalyze}>
                {loadingAnalyze ? (
                  <><span className="spinner" aria-hidden="true" />Структурирую...</>
                ) : (
                  <>Структурировать с ИИ</>
                )}
              </button>
            </div>
          </div>

          {error && <div className="alert alert-error" role="alert"><span className="alert-dot" />{error}</div>}
          {info && <div className="alert alert-info" role="status"><span className="alert-dot" />{info}</div>}
        </section>

        <section className="panel panel-result">
          <div className="panel-head">
            <div>
              <p className="panel-kicker">Шаг 2</p>
              <h2 className="panel-title">Структурированный результат</h2>
              <p className="panel-sub">Проверьте и отредактируйте поля перед экспортом в PDF.</p>
            </div>
            <button type="button" className="btn btn-primary btn-export" onClick={onExport} disabled={!hasResult || loadingExport || loadingAnalyze}>
              {loadingExport ? (<><span className="spinner" aria-hidden="true" />Создаю PDF...</>) : (<>Скачать PDF</>)}
            </button>
          </div>

          {!hasResult ? (
            <div className="empty-state">
              <div className="empty-icon">
                <svg width="28" height="28" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                  <path d="M9 12h6M9 16h4M7 3h7l5 5v11a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2Z" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round"/>
                </svg>
              </div>
              <h3>Пока пусто</h3>
              <p>Добавьте заметки слева и нажмите «Структурировать с ИИ». Здесь появится аккуратная структура, которую можно отредактировать и экспортировать в PDF.</p>
            </div>
          ) : (
            <div className="result-form">
              <div className="form-grid">
                <label className="field">
                  <span className="field-label">Название встречи</span>
                  <input className="input" value={meeting.title} onChange={(e) => updateField('title', e.target.value)} placeholder="Например: Еженедельный синк команды" />
                </label>
                <label className="field">
                  <span className="field-label">Дата</span>
                  <input className="input" value={meeting.date} onChange={(e) => updateField('date', e.target.value)} placeholder="2026-05-14" />
                </label>
                <label className="field">
                  <span className="field-label">Длительность</span>
                  <input className="input" value={meeting.duration} onChange={(e) => updateField('duration', e.target.value)} placeholder="45 минут" />
                </label>
                <label className="field field-full">
                  <span className="field-label">Участники (через запятую)</span>
                  <input
                    className="input"
                    value={participantsText}
                    onChange={(e) => updateField('participants', e.target.value.split(',').map((s) => s.trim()).filter(Boolean))}
                    placeholder="Анна, Илья, Мария"
                  />
                </label>
              </div>

              <div className="field">
                <span className="field-label">Краткое резюме (по одному пункту на строку)</span>
                <textarea className="input textarea" rows={4} value={listToText(meeting.summary)} onChange={(e) => updateField('summary', normalizeList(e.target.value))} placeholder="Ключевые итоги встречи..." />
              </div>

              <div className="subsection">
                <div className="subsection-head">
                  <span className="field-label">Обсуждённые темы</span>
                  <button type="button" className="btn btn-small btn-ghost" onClick={addTopic}>+ Добавить тему</button>
                </div>
                <div className="topics-list">
                  {meeting.topics.length === 0 && <p className="muted-inline">Темы не добавлены.</p>}
                  {meeting.topics.map((t, i) => (
                    <div className="topic-edit" key={i}>
                      <div className="topic-edit-head">
                        <input className="input input-topic-title" value={t.title} onChange={(e) => updateTopic(i, { title: e.target.value })} placeholder={`Тема ${i + 1}`} />
                        <button type="button" className="btn-icon" onClick={() => removeTopic(i)} aria-label="Удалить тему" title="Удалить">
                          <svg width="16" height="16" viewBox="0 0 24 24" fill="none"><path d="M6 6l12 12M18 6 6 18" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round"/></svg>
                        </button>
                      </div>
                      <textarea className="input textarea" rows={2} value={t.notes} onChange={(e) => updateTopic(i, { notes: e.target.value })} placeholder="Краткие заметки по теме..." />
                    </div>
                  ))}
                </div>
              </div>

              <div className="field">
                <span className="field-label">Принятые решения (по одному на строку)</span>
                <textarea className="input textarea" rows={3} value={listToText(meeting.decisions)} onChange={(e) => updateField('decisions', normalizeList(e.target.value))} placeholder="Что решили..." />
              </div>

              <div className="subsection">
                <div className="subsection-head">
                  <span className="field-label">Задачи и следующие шаги</span>
                  <button type="button" className="btn btn-small btn-ghost" onClick={addActionItem}>+ Добавить задачу</button>
                </div>
                <div className="actions-table-wrap">
                  <table className="actions-table">
                    <thead>
                      <tr>
                        <th className="at-task">Задача</th>
                        <th className="at-owner">Ответственный</th>
                        <th className="at-due">Срок</th>
                        <th className="at-status">Статус</th>
                        <th className="at-del"></th>
                      </tr>
                    </thead>
                    <tbody>
                      {meeting.action_items.length === 0 && (
                        <tr><td colSpan={5} className="empty-row">Задач нет. Добавьте вручную или сгенерируйте из заметок.</td></tr>
                      )}
                      {meeting.action_items.map((a, i) => (
                        <tr key={i}>
                          <td><input className="input input-cell" value={a.task} onChange={(e) => updateActionItem(i, { task: e.target.value })} placeholder="Что сделать" /></td>
                          <td><input className="input input-cell" value={a.owner} onChange={(e) => updateActionItem(i, { owner: e.target.value })} placeholder="Кто" /></td>
                          <td><input className="input input-cell" value={a.due_date} onChange={(e) => updateActionItem(i, { due_date: e.target.value })} placeholder="Срок" /></td>
                          <td>
                            <select className="input input-cell select-cell" value={a.status || 'Open'} onChange={(e) => updateActionItem(i, { status: e.target.value })}>
                              <option value="Open">Open</option>
                              <option value="In progress">In progress</option>
                              <option value="Done">Done</option>
                            </select>
                          </td>
                          <td className="cell-del">
                            <button type="button" className="btn-icon" onClick={() => removeActionItem(i)} aria-label="Удалить задачу" title="Удалить">
                              <svg width="16" height="16" viewBox="0 0 24 24" fill="none"><path d="M6 6l12 12M18 6 6 18" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round"/></svg>
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>

              <div className="field">
                <span className="field-label">Риски и открытые вопросы (по одному на строку)</span>
                <textarea className="input textarea" rows={3} value={listToText(meeting.risks_open_questions)} onChange={(e) => updateField('risks_open_questions', normalizeList(e.target.value))} placeholder="Риски, блокеры, открытые вопросы..." />
              </div>
            </div>
          )}
        </section>
      </main>

      <footer className="app-footer">
        <span>ИИ-структурирование заметок и экспорт в PDF</span>
        <span className="app-footer-note">Ключ API хранится локально в <code>backend/.env</code></span>
      </footer>
    </div>
  )
}
