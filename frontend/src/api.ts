import type { MeetingNotes } from './types'

async function handleResponse<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let detail = `Ошибка запроса (${res.status})`
    try {
      const body = await res.json()
      if (body && typeof body.detail === 'string') detail = body.detail
    } catch {
      // ignore json parse errors
    }
    throw new Error(detail)
  }
  return res.json() as Promise<T>
}

export async function analyzeNotes(notes: string, language: string): Promise<MeetingNotes> {
  const res = await fetch('/api/analyze', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ notes, language, tone: 'professional' }),
  })
  const data = await handleResponse<{ data: MeetingNotes }>(res)
  return data.data
}

export async function exportPdf(data: MeetingNotes): Promise<Blob> {
  const res = await fetch('/api/export/pdf', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ data }),
  })
  if (!res.ok) {
    let detail = `Ошибка экспорта (${res.status})`
    try {
      const body = await res.json()
      if (body && typeof body.detail === 'string') detail = body.detail
    } catch {
      // ignore
    }
    throw new Error(detail)
  }
  return res.blob()
}
