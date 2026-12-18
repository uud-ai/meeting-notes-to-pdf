import { useEffect, useRef, useState, type ChangeEvent } from 'react'
import { ApiError, analyzeNotes, exportPdf, extractDocument } from './api'
import { getTranslations, type ErrorCode, type Translation } from './i18n'
import type { ActionItem, ActionStatus, Language, MeetingNotes, Tone, Topic } from './types'
import { ACTION_STATUSES, MAX_NOTES_CHARS, emptyMeeting } from './types'

const DRAFT_KEY = 'meeting-notes:draft:v1'
const LANGUAGE_KEY = 'meeting-notes:language'
const MAX_TEXT_FILE_BYTES = 512 * 1024
const MAX_DOCUMENT_BYTES = 5 * 1024 * 1024

interface Alert {
  kind: 'error' | 'info'
  text: string
}

interface Draft {
  rawNotes: string
  language: Language
  tone: Tone
  hasResult: boolean
  meeting: MeetingNotes
  participantsText: string
  summaryText: string
  decisionsText: string
  risksText: string
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function asString(value: unknown): string {
  return typeof value === 'string' ? value : ''
}

function asStringList(value: unknown): string[] {
  return Array.isArray(value) ? value.filter((item): item is string => typeof item === 'string') : []
}

function readStorage(key: string): string | null {
  try {
    return window.localStorage.getItem(key)
  } catch {
    return null
  }
}

function writeStorage(key: string, value: string): void {
  try {
    window.localStorage.setItem(key, value)
  } catch {
    // Storage may be unavailable (private mode / quota); the app still works without drafts.
  }
}

function removeStorage(key: string): void {
  try {
    window.localStorage.removeItem(key)
  } catch {
    // ignore
  }
}

function detectLanguage(): Language {
  const saved = readStorage(LANGUAGE_KEY)
  if (saved === 'en' || saved === 'ru') return saved
  const browser = typeof navigator !== 'undefined' ? navigator.language.toLowerCase() : 'ru'
  return browser.startsWith('en') ? 'en' : 'ru'
}

function sanitizeMeeting(value: unknown, fallbackLanguage: Language): MeetingNotes {
  if (!isRecord(value)) return emptyMeeting(fallbackLanguage)
  const topics: Topic[] = Array.isArray(value.topics)
    ? value.topics
        .filter(isRecord)
        .map((topic) => ({ title: asString(topic.title), notes: asString(topic.notes) }))
    : []
  const actionItems: ActionItem[] = Array.isArray(value.action_items)
    ? value.action_items.filter(isRecord).map((item) => {
        const rawStatus = item.status
        const status: ActionStatus = ACTION_STATUSES.includes(rawStatus as ActionStatus)
          ? (rawStatus as ActionStatus)
          : 'Open'
        return {
          owner: asString(item.owner),
          task: asString(item.task),
          due_date: asString(item.due_date),
          status,
        }
      })
    : []
  return {
    language: value.language === 'en' || value.language === 'ru' ? value.language : fallbackLanguage,
    title: asString(value.title),
    date: asString(value.date),
    duration: asString(value.duration),
    participants: asStringList(value.participants),
    summary: asStringList(value.summary),
    topics,
    decisions: asStringList(value.decisions),
    action_items: actionItems,
    risks_open_questions: asStringList(value.risks_open_questions),
  }
}

function loadDraft(): Draft | null {
  const raw = readStorage(DRAFT_KEY)
  if (!raw) return null
  try {
    const parsed: unknown = JSON.parse(raw)
    if (!isRecord(parsed)) return null
    const rawNotes = asString(parsed.rawNotes)
    const hasResult = parsed.hasResult === true
    if (!rawNotes.trim() && !hasResult) return null
    const language: Language = parsed.language === 'en' ? 'en' : 'ru'
    const tone: Tone =
      parsed.tone === 'friendly' || parsed.tone === 'concise' ? parsed.tone : 'professional'
    // The selected language drives the document labels; keep the restored
    // result in sync with it (content is re-generated on the next analysis).
    const meeting = { ...sanitizeMeeting(parsed.meeting, language), language }
    return {
      rawNotes,
      language,
      tone,
      hasResult,
      meeting,
      participantsText:
        typeof parsed.participantsText === 'string'
          ? parsed.participantsText
          : meeting.participants.join(', '),
      summaryText:
        typeof parsed.summaryText === 'string' ? parsed.summaryText : meeting.summary.join('\n'),
      decisionsText:
        typeof parsed.decisionsText === 'string' ? parsed.decisionsText : meeting.decisions.join('\n'),
      risksText:
        typeof parsed.risksText === 'string'
          ? parsed.risksText
          : meeting.risks_open_questions.join('\n'),
    }
  } catch {
    return null
  }
}

function saveDraft(draft: Draft): void {
  if (!draft.rawNotes.trim() && !draft.hasResult) {
    removeStorage(DRAFT_KEY)
    return
  }
  writeStorage(DRAFT_KEY, JSON.stringify(draft))
}

function parseParticipants(text: string): string[] {
  return text
    .split(/[,;\n]+/)
    .map((item) => item.trim())
    .filter(Boolean)
}

function linesToArray(text: string): string[] {
  return text
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean)
}

function decodeBuffer(buffer: ArrayBuffer): string {
  const bytes = new Uint8Array(buffer)
  if (bytes.length === 0) return ''
  if (bytes[0] === 0xff && bytes[1] === 0xfe) return new TextDecoder('utf-16le').decode(bytes)
  if (bytes[0] === 0xfe && bytes[1] === 0xff) return new TextDecoder('utf-16be').decode(bytes)
  try {
    return new TextDecoder('utf-8', { fatal: true }).decode(bytes)
  } catch {
    // Windows-1251 is the most common legacy encoding for Russian .txt files.
    try {
      return new TextDecoder('windows-1251').decode(bytes)
    } catch {
      return new TextDecoder().decode(bytes)
    }
  }
}

type SupportedFileKind = 'text' | 'document'

function supportedFileKind(file: File): SupportedFileKind | null {
  if (/\.(txt|md|markdown)$/i.test(file.name)) return 'text'
  if (/\.(docx|pdf)$/i.test(file.name)) return 'document'
  if (file.type === 'text/plain' || file.type === 'text/markdown') return 'text'
  return null
}

function downloadBlob(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  link.rel = 'noopener'
  document.body.appendChild(link)
  link.click()
  link.remove()
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}

function describeError(error: unknown, t: Translation): string {
  if (error instanceof ApiError) {
    return t.errors[error.code as ErrorCode] ?? t.errors.unknown
  }
  return t.errors.unknown
}

export default function App() {
  const [bootstrap] = useState(() => {
    const draft = loadDraft()
    return { draft, language: draft?.language ?? detectLanguage() }
  })
  const initialDraft = bootstrap.draft

  const [language, setLanguage] = useState<Language>(bootstrap.language)
  const t = getTranslations(language)

  const [rawNotes, setRawNotes] = useState(initialDraft?.rawNotes ?? '')
  const [tone, setTone] = useState<Tone>(initialDraft?.tone ?? 'professional')
  const [meeting, setMeeting] = useState<MeetingNotes>(
    () => initialDraft?.meeting ?? emptyMeeting(bootstrap.language),
  )
  const [hasResult, setHasResult] = useState(initialDraft?.hasResult ?? false)
  const [participantsText, setParticipantsText] = useState(initialDraft?.participantsText ?? '')
  const [summaryText, setSummaryText] = useState(initialDraft?.summaryText ?? '')
  const [decisionsText, setDecisionsText] = useState(initialDraft?.decisionsText ?? '')
  const [risksText, setRisksText] = useState(initialDraft?.risksText ?? '')
  const [loadingAnalyze, setLoadingAnalyze] = useState(false)
  const [loadingExport, setLoadingExport] = useState(false)
  const [loadingExtract, setLoadingExtract] = useState(false)
  const [alert, setAlert] = useState<Alert | null>(() =>
    initialDraft
      ? { kind: 'info', text: getTranslations(bootstrap.language).messages.draftRestored }
      : null,
  )
  const fileInputRef = useRef<HTMLInputElement>(null)

  const overLimit = rawNotes.length > MAX_NOTES_CHARS

  useEffect(() => {
    document.documentElement.lang = language
    document.title = t.pageTitle
    writeStorage(LANGUAGE_KEY, language)
  }, [language, t.pageTitle])

  useEffect(() => {
    const timer = window.setTimeout(() => {
      saveDraft({
        rawNotes,
        language,
        tone,
        hasResult,
        meeting,
        participantsText,
        summaryText,
        decisionsText,
        risksText,
      })
    }, 300)
    return () => window.clearTimeout(timer)
  }, [
    rawNotes,
    language,
    tone,
    hasResult,
    meeting,
    participantsText,
    summaryText,
    decisionsText,
    risksText,
  ])

  const onLanguageChange = (next: Language) => {
    if (next === language) return
    setLanguage(next)
    setMeeting((prev) => ({ ...prev, language: next }))
    setAlert(
      hasResult
        ? { kind: 'info', text: getTranslations(next).messages.languageChanged }
        : null,
    )
  }

  const onAnalyze = async () => {
    setAlert(null)
    const notes = rawNotes.trim()
    if (!notes) {
      setAlert({ kind: 'error', text: t.messages.emptyNotes })
      return
    }
    if (notes.length > MAX_NOTES_CHARS) {
      setAlert({ kind: 'error', text: t.messages.tooLong })
      return
    }
    setLoadingAnalyze(true)
    try {
      const result = await analyzeNotes(notes, language, tone)
      // The API is typed, but sanitize anyway so a malformed/partial response
      // cannot crash the editable form.
      const normalized: MeetingNotes = { ...sanitizeMeeting(result, language), language }
      setMeeting(normalized)
      setParticipantsText(normalized.participants.join(', '))
      setSummaryText(normalized.summary.join('\n'))
      setDecisionsText(normalized.decisions.join('\n'))
      setRisksText(normalized.risks_open_questions.join('\n'))
      setHasResult(true)
      setAlert({ kind: 'info', text: t.messages.analyzeSuccess })
    } catch (error: unknown) {
      setAlert({ kind: 'error', text: describeError(error, t) })
    } finally {
      setLoadingAnalyze(false)
    }
  }

  const buildExportData = (): MeetingNotes => ({
    ...meeting,
    participants: parseParticipants(participantsText),
    summary: linesToArray(summaryText),
    decisions: linesToArray(decisionsText),
    risks_open_questions: linesToArray(risksText),
  })

  const onExport = async () => {
    setAlert(null)
    setLoadingExport(true)
    try {
      const data = buildExportData()
      const { blob, filename } = await exportPdf(data)
      downloadBlob(blob, filename)
      setAlert({ kind: 'info', text: t.messages.exportSuccess })
    } catch (error: unknown) {
      setAlert({ kind: 'error', text: describeError(error, t) })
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
    setRawNotes(t.sampleNotes)
    setAlert({ kind: 'info', text: t.messages.sampleLoaded })
  }

  const onClearNotes = () => {
    setRawNotes('')
    setAlert(null)
  }

  const onFileChange = async (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0]
    // Reset so selecting the same file again still triggers a change event.
    event.target.value = ''
    if (!file) return
    const kind = supportedFileKind(file)
    if (!kind) {
      setAlert({ kind: 'error', text: t.messages.fileWrongType })
      return
    }
    if (kind === 'text') {
      if (file.size > MAX_TEXT_FILE_BYTES) {
        setAlert({ kind: 'error', text: t.messages.fileTooLarge })
        return
      }
      try {
        const buffer = await file.arrayBuffer()
        const text = decodeBuffer(buffer)
        setRawNotes(text)
        if (text.length > MAX_NOTES_CHARS) {
          setAlert({ kind: 'error', text: t.messages.tooLong })
        } else {
          setAlert({ kind: 'info', text: t.messages.fileLoaded(file.name) })
        }
      } catch {
        setAlert({ kind: 'error', text: t.messages.fileReadError })
      }
      return
    }

    if (file.size > MAX_DOCUMENT_BYTES) {
      setAlert({ kind: 'error', text: t.messages.documentTooLarge })
      return
    }
    if (file.size === 0) {
      setAlert({ kind: 'error', text: t.messages.fileReadError })
      return
    }
    setAlert(null)
    setLoadingExtract(true)
    try {
      const extracted = await extractDocument(file)
      setRawNotes(extracted.text)
      setAlert({
        kind: 'info',
        text: extracted.truncated
          ? t.messages.fileTruncated(file.name)
          : t.messages.fileLoaded(file.name),
      })
    } catch (error: unknown) {
      setAlert({ kind: 'error', text: describeError(error, t) })
    } finally {
      setLoadingExtract(false)
    }
  }

  return (
    <div className="app">
      <div className="bg-orb bg-orb-a" aria-hidden="true" />
      <div className="bg-orb bg-orb-b" aria-hidden="true" />
      <header className="topbar">
        <div className="brand">
          <div className="brand-mark" aria-hidden="true">
            <svg width="22" height="22" viewBox="0 0 24 24" fill="none">
              <path d="M7 3h7l5 5v11a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2Z" stroke="currentColor" strokeWidth="1.6" />
              <path d="M14 3v4a1 1 0 0 0 1 1h4" stroke="currentColor" strokeWidth="1.6" />
              <path d="M8.5 13h7M8.5 17h4.5" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
            </svg>
          </div>
          <div>
            <div className="brand-name">Meeting Notes → PDF</div>
            <div className="brand-tag">{t.brandTag}</div>
          </div>
        </div>
        <div className="topbar-actions">
          <div className="topbar-field">
            <label className="lang-label" htmlFor="tone">
              {t.tone}
            </label>
            <select
              id="tone"
              className="select"
              value={tone}
              onChange={(e) => setTone(e.target.value as Tone)}
              disabled={loadingAnalyze}
            >
              <option value="professional">{t.tones.professional}</option>
              <option value="friendly">{t.tones.friendly}</option>
              <option value="concise">{t.tones.concise}</option>
            </select>
          </div>
          <div className="topbar-field">
            <label className="lang-label" htmlFor="lang">
              {t.outputLanguage}
            </label>
            <select
              id="lang"
              className="select"
              value={language}
              onChange={(e) => onLanguageChange(e.target.value as Language)}
              disabled={loadingAnalyze}
            >
              <option value="ru">{t.languages.ru}</option>
              <option value="en">{t.languages.en}</option>
            </select>
          </div>
        </div>
      </header>

      <main className="workspace">
        <section className="panel panel-input" aria-labelledby="input-title">
          <div className="panel-head">
            <div>
              <p className="panel-kicker">{t.step1}</p>
              <h2 className="panel-title" id="input-title">
                {t.inputTitle}
              </h2>
              <p className="panel-sub">{t.inputSub}</p>
            </div>
            <div className="panel-head-actions">
              <button
                type="button"
                className="btn btn-ghost"
                onClick={() => fileInputRef.current?.click()}
                disabled={loadingExtract || loadingAnalyze || loadingExport}
              >
                {loadingExtract ? (
                  <>
                    <span className="spinner" aria-hidden="true" />
                    {t.extracting}
                  </>
                ) : (
                  t.uploadFile
                )}
              </button>
              <input
                ref={fileInputRef}
                className="visually-hidden"
                type="file"
                accept=".txt,.md,.markdown,.docx,.pdf,text/plain,text/markdown,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                onChange={onFileChange}
                tabIndex={-1}
                aria-hidden="true"
              />
              <button
                type="button"
                className="btn btn-ghost"
                onClick={onLoadSample}
                disabled={loadingExtract}
              >
                {t.loadSample}
              </button>
            </div>
          </div>

          <label className="visually-hidden" htmlFor="notes-input">
            {t.notesLabel}
          </label>
          <textarea
            id="notes-input"
            className="notes-input"
            placeholder={t.notesPlaceholder}
            value={rawNotes}
            onChange={(e) => setRawNotes(e.target.value)}
            spellCheck={false}
          />

          <div className="input-footer">
            <span className={overLimit ? 'char-count char-count-over' : 'char-count'}>
              {rawNotes.length.toLocaleString(t.locale)} / {MAX_NOTES_CHARS.toLocaleString(t.locale)}{' '}
              {t.charsSuffix}
            </span>
            <div className="input-footer-actions">
              <button
                type="button"
                className="btn btn-ghost"
                onClick={onClearNotes}
                disabled={loadingExtract}
              >
                {t.clear}
              </button>
              <button
                type="button"
                className="btn btn-primary"
                onClick={onAnalyze}
                disabled={loadingAnalyze || loadingExport || loadingExtract}
              >
                {loadingAnalyze ? (
                  <>
                    <span className="spinner" aria-hidden="true" />
                    {t.analyzing}
                  </>
                ) : (
                  t.analyze
                )}
              </button>
            </div>
          </div>

          {alert && (
            <div
              className={alert.kind === 'error' ? 'alert alert-error' : 'alert alert-info'}
              role={alert.kind === 'error' ? 'alert' : 'status'}
            >
              <span className="alert-dot" aria-hidden="true" />
              <span>{alert.text}</span>
            </div>
          )}
        </section>

        <section className="panel panel-result" aria-labelledby="result-title">
          <div className="panel-head">
            <div>
              <p className="panel-kicker">{t.step2}</p>
              <h2 className="panel-title" id="result-title">
                {t.resultTitle}
              </h2>
              <p className="panel-sub">{t.resultSub}</p>
            </div>
            <button
              type="button"
              className="btn btn-primary btn-export"
              onClick={onExport}
              disabled={!hasResult || loadingExport || loadingAnalyze || loadingExtract}
            >
              {loadingExport ? (
                <>
                  <span className="spinner" aria-hidden="true" />
                  {t.exporting}
                </>
              ) : (
                t.exportPdf
              )}
            </button>
          </div>

          {!hasResult ? (
            <div className="empty-state">
              <div className="empty-icon" aria-hidden="true">
                <svg width="28" height="28" viewBox="0 0 24 24" fill="none">
                  <path
                    d="M9 12h6M9 16h4M7 3h7l5 5v11a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2Z"
                    stroke="currentColor"
                    strokeWidth="1.5"
                    strokeLinecap="round"
                  />
                </svg>
              </div>
              <h3>{t.emptyTitle}</h3>
              <p>{t.emptyText}</p>
            </div>
          ) : (
            <div className="result-form">
              <div className="form-grid">
                <label className="field">
                  <span className="field-label">{t.fieldTitle}</span>
                  <input
                    className="input"
                    value={meeting.title}
                    onChange={(e) => updateField('title', e.target.value)}
                    placeholder={t.placeholderTitle}
                  />
                </label>
                <label className="field">
                  <span className="field-label">{t.fieldDate}</span>
                  <input
                    className="input"
                    value={meeting.date}
                    onChange={(e) => updateField('date', e.target.value)}
                    placeholder={t.placeholderDate}
                  />
                </label>
                <label className="field">
                  <span className="field-label">{t.fieldDuration}</span>
                  <input
                    className="input"
                    value={meeting.duration}
                    onChange={(e) => updateField('duration', e.target.value)}
                    placeholder={t.placeholderDuration}
                  />
                </label>
                <label className="field field-full">
                  <span className="field-label">{t.fieldParticipants}</span>
                  <input
                    className="input"
                    value={participantsText}
                    onChange={(e) => setParticipantsText(e.target.value)}
                    placeholder={t.placeholderParticipants}
                  />
                </label>
              </div>

              <label className="field">
                <span className="field-label">{t.fieldSummary}</span>
                <textarea
                  className="input textarea"
                  rows={4}
                  value={summaryText}
                  onChange={(e) => setSummaryText(e.target.value)}
                  placeholder={t.placeholderSummary}
                />
              </label>

              <div className="subsection">
                <div className="subsection-head">
                  <span className="field-label" id="topics-label">
                    {t.topics}
                  </span>
                  <button type="button" className="btn btn-small btn-ghost" onClick={addTopic}>
                    {t.addTopic}
                  </button>
                </div>
                <div className="topics-list" aria-labelledby="topics-label">
                  {meeting.topics.length === 0 && <p className="muted-inline">{t.noTopics}</p>}
                  {meeting.topics.map((topic, i) => (
                    <div className="topic-edit" key={i}>
                      <div className="topic-edit-head">
                        <input
                          className="input input-topic-title"
                          value={topic.title}
                          onChange={(e) => updateTopic(i, { title: e.target.value })}
                          placeholder={`${t.topic} ${i + 1}`}
                          aria-label={`${t.topic} ${i + 1}`}
                        />
                        <button
                          type="button"
                          className="btn-icon"
                          onClick={() => removeTopic(i)}
                          aria-label={`${t.deleteTopic} ${i + 1}`}
                          title={t.deleteTopic}
                        >
                          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                            <path
                              d="M6 6l12 12M18 6 6 18"
                              stroke="currentColor"
                              strokeWidth="1.7"
                              strokeLinecap="round"
                            />
                          </svg>
                        </button>
                      </div>
                      <textarea
                        className="input textarea"
                        rows={2}
                        value={topic.notes}
                        onChange={(e) => updateTopic(i, { notes: e.target.value })}
                        placeholder={t.topicNotesPlaceholder}
                        aria-label={t.topicNotesLabel}
                      />
                    </div>
                  ))}
                </div>
              </div>

              <label className="field">
                <span className="field-label">{t.decisions}</span>
                <textarea
                  className="input textarea"
                  rows={3}
                  value={decisionsText}
                  onChange={(e) => setDecisionsText(e.target.value)}
                  placeholder={t.placeholderDecisions}
                />
              </label>

              <div className="subsection">
                <div className="subsection-head">
                  <span className="field-label" id="actions-label">
                    {t.actions}
                  </span>
                  <button type="button" className="btn btn-small btn-ghost" onClick={addActionItem}>
                    {t.addAction}
                  </button>
                </div>
                <div className="actions-table-wrap">
                  <table className="actions-table" aria-labelledby="actions-label">
                    <caption className="visually-hidden">{t.actions}</caption>
                    <thead>
                      <tr>
                        <th scope="col" className="at-task">
                          {t.colTask}
                        </th>
                        <th scope="col" className="at-owner">
                          {t.colOwner}
                        </th>
                        <th scope="col" className="at-due">
                          {t.colDue}
                        </th>
                        <th scope="col" className="at-status">
                          {t.colStatus}
                        </th>
                        <th scope="col" className="at-del">
                          <span className="visually-hidden">{t.deleteAction}</span>
                        </th>
                      </tr>
                    </thead>
                    <tbody>
                      {meeting.action_items.length === 0 && (
                        <tr>
                          <td colSpan={5} className="empty-row">
                            {t.noActions}
                          </td>
                        </tr>
                      )}
                      {meeting.action_items.map((item, i) => (
                        <tr key={i}>
                          <td>
                            <input
                              className="input input-cell"
                              value={item.task}
                              onChange={(e) => updateActionItem(i, { task: e.target.value })}
                              placeholder={t.placeholderTask}
                              aria-label={t.colTask}
                            />
                          </td>
                          <td>
                            <input
                              className="input input-cell"
                              value={item.owner}
                              onChange={(e) => updateActionItem(i, { owner: e.target.value })}
                              placeholder={t.placeholderOwner}
                              aria-label={t.colOwner}
                            />
                          </td>
                          <td>
                            <input
                              className="input input-cell"
                              value={item.due_date}
                              onChange={(e) => updateActionItem(i, { due_date: e.target.value })}
                              placeholder={t.placeholderDue}
                              aria-label={t.colDue}
                            />
                          </td>
                          <td>
                            <select
                              className="input input-cell select-cell"
                              value={item.status || 'Open'}
                              onChange={(e) =>
                                updateActionItem(i, { status: e.target.value as ActionStatus })
                              }
                              aria-label={t.colStatus}
                            >
                              {ACTION_STATUSES.map((status) => (
                                <option key={status} value={status}>
                                  {t.statuses[status]}
                                </option>
                              ))}
                            </select>
                          </td>
                          <td className="cell-del">
                            <button
                              type="button"
                              className="btn-icon"
                              onClick={() => removeActionItem(i)}
                              aria-label={`${t.deleteAction} ${i + 1}`}
                              title={t.deleteAction}
                            >
                              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                                <path
                                  d="M6 6l12 12M18 6 6 18"
                                  stroke="currentColor"
                                  strokeWidth="1.7"
                                  strokeLinecap="round"
                                />
                              </svg>
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>

              <label className="field">
                <span className="field-label">{t.risks}</span>
                <textarea
                  className="input textarea"
                  rows={3}
                  value={risksText}
                  onChange={(e) => setRisksText(e.target.value)}
                  placeholder={t.placeholderRisks}
                />
              </label>
            </div>
          )}
        </section>
      </main>

      <footer className="app-footer">
        <span>{t.footerLeft}</span>
        <span className="app-footer-note">{t.footerNote}</span>
      </footer>
    </div>
  )
}
