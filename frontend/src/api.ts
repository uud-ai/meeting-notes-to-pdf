import type { Language, MeetingNotes, Tone } from './types'

const ANALYZE_TIMEOUT_MS = 180_000
const EXPORT_TIMEOUT_MS = 60_000
const EXTRACT_TIMEOUT_MS = 60_000

// Empty by default: the backend serves the built SPA from the same origin.
// For split hosting (GitHub Pages frontend + Render backend) VITE_API_BASE_URL
// is set at build time to the backend origin.
const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? '').trim().replace(/\/+$/, '')

export interface ApiFieldError {
  field: string
  message: string
}

export class ApiError extends Error {
  readonly code: string
  readonly status: number | null
  readonly requestId?: string
  readonly fields?: ApiFieldError[]
  readonly retryAfter?: number

  constructor(options: {
    code: string
    status?: number | null
    message?: string
    requestId?: string
    fields?: ApiFieldError[]
    retryAfter?: number
  }) {
    super(options.message || options.code)
    this.name = 'ApiError'
    this.code = options.code
    this.status = options.status ?? null
    this.requestId = options.requestId
    this.fields = options.fields
    this.retryAfter = options.retryAfter
  }
}

interface ErrorEnvelope {
  error?: {
    code?: unknown
    message?: unknown
    request_id?: unknown
    fields?: unknown
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function fallbackCodeForStatus(status: number): string {
  if (status === 413) return 'payload_too_large'
  if (status === 429) return 'rate_limited'
  if (status === 404) return 'not_found'
  if (status >= 500) return 'internal_error'
  return 'unknown'
}

function parseRetryAfter(value: string | null): number | undefined {
  if (!value) return undefined
  const seconds = Number.parseInt(value, 10)
  return Number.isFinite(seconds) && seconds > 0 ? seconds : undefined
}

async function errorFromResponse(res: Response): Promise<ApiError> {
  const headerRequestId = res.headers.get('x-request-id') || undefined
  const retryAfter = parseRetryAfter(res.headers.get('retry-after'))
  let body: ErrorEnvelope | null = null
  try {
    body = (await res.json()) as ErrorEnvelope
  } catch {
    body = null
  }
  const error = body && typeof body === 'object' ? body.error : undefined
  if (error && typeof error === 'object') {
    const code = typeof error.code === 'string' && error.code ? error.code : fallbackCodeForStatus(res.status)
    const requestId = typeof error.request_id === 'string' ? error.request_id : headerRequestId
    const fields = Array.isArray(error.fields)
      ? error.fields
          .filter(
            (item): item is ApiFieldError =>
              typeof item === 'object' &&
              item !== null &&
              typeof (item as ApiFieldError).field === 'string' &&
              typeof (item as ApiFieldError).message === 'string',
          )
          .map((item) => ({ field: item.field, message: item.message }))
      : undefined
    return new ApiError({
      code,
      status: res.status,
      message: typeof error.message === 'string' ? error.message : undefined,
      requestId,
      fields: fields && fields.length > 0 ? fields : undefined,
      retryAfter,
    })
  }
  return new ApiError({
    code: fallbackCodeForStatus(res.status),
    status: res.status,
    requestId: headerRequestId,
    retryAfter,
  })
}

async function requestWithTimeout<T>(
  url: string,
  init: RequestInit,
  timeoutMs: number,
  handle: (res: Response) => Promise<T>,
): Promise<T> {
  const controller = new AbortController()
  const timer = window.setTimeout(() => controller.abort(), timeoutMs)
  try {
    const res = await fetch(url, { ...init, signal: controller.signal })
    // Keep the timeout armed while the body is read: a server that sends
    // headers and then stalls must not leave the UI spinning forever.
    return await handle(res)
  } catch (error: unknown) {
    if (controller.signal.aborted) {
      throw new ApiError({ code: 'timeout', message: 'Request timed out' })
    }
    if (error instanceof ApiError) throw error
    throw new ApiError({ code: 'network', message: error instanceof Error ? error.message : undefined })
  } finally {
    window.clearTimeout(timer)
  }
}

export async function analyzeNotes(
  notes: string,
  language: Language,
  tone: Tone,
): Promise<MeetingNotes> {
  return requestWithTimeout(
    `${API_BASE}/api/analyze`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
      body: JSON.stringify({ notes, language, tone }),
    },
    ANALYZE_TIMEOUT_MS,
    async (res) => {
      if (!res.ok) throw await errorFromResponse(res)
      let body: unknown
      try {
        body = await res.json()
      } catch {
        throw new ApiError({ code: 'ai_invalid_response', status: res.status })
      }
      if (!isRecord(body) || !isRecord(body.data)) {
        throw new ApiError({ code: 'ai_invalid_response', status: res.status })
      }
      return body.data as unknown as MeetingNotes
    },
  )
}

export interface ExtractedDocument {
  text: string
  truncated: boolean
}

export async function extractDocument(file: File): Promise<ExtractedDocument> {
  const form = new FormData()
  form.append('file', file, file.name)
  return requestWithTimeout(
    `${API_BASE}/api/extract`,
    {
      method: 'POST',
      headers: { Accept: 'application/json' },
      body: form,
    },
    EXTRACT_TIMEOUT_MS,
    async (res) => {
      if (!res.ok) throw await errorFromResponse(res)
      let body: unknown
      try {
        body = await res.json()
      } catch {
        throw new ApiError({ code: 'document_invalid', status: res.status })
      }
      if (!isRecord(body) || !isRecord(body.data) || typeof body.data.text !== 'string') {
        throw new ApiError({ code: 'document_invalid', status: res.status })
      }
      return { text: body.data.text, truncated: body.data.truncated === true }
    },
  )
}

export function filenameFromDisposition(header: string | null, fallbackDate: string): string {
  const fallback = `meeting-notes_${fallbackDate || new Date().toISOString().slice(0, 10)}.pdf`
  if (!header) return fallback
  const match = /filename\*?=(?:UTF-8''|")?([^";]+)"?/i.exec(header)
  if (!match) return fallback
  let name = match[1].trim()
  try {
    name = decodeURIComponent(name)
  } catch {
    // keep the raw value if it is not valid percent-encoding
  }
  name = name.replace(/[\\/:*?"<>|\u0000-\u001f]/g, '').trim()
  if (!name.toLowerCase().endsWith('.pdf')) return fallback
  return name
}

export async function exportPdf(data: MeetingNotes): Promise<{ blob: Blob; filename: string }> {
  return requestWithTimeout(
    `${API_BASE}/api/export/pdf`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Accept: 'application/pdf' },
      body: JSON.stringify({ data }),
    },
    EXPORT_TIMEOUT_MS,
    async (res) => {
      if (!res.ok) throw await errorFromResponse(res)
      let blob: Blob
      try {
        blob = await res.blob()
        const signature = new Uint8Array(await blob.slice(0, 5).arrayBuffer())
        const isPdf = signature.length === 5 && String.fromCharCode(...signature) === '%PDF-'
        if (!isPdf) throw new Error('not a PDF')
      } catch {
        throw new ApiError({ code: 'pdf_error', status: res.status })
      }
      const filename = filenameFromDisposition(res.headers.get('content-disposition'), data.date)
      return { blob, filename }
    },
  )
}
