export type Language = 'ru' | 'en'

export type Tone = 'professional' | 'friendly' | 'concise'

export type ActionStatus = 'Open' | 'In progress' | 'Done'

export const ACTION_STATUSES: ActionStatus[] = ['Open', 'In progress', 'Done']

export const MAX_NOTES_CHARS = 60_000

export interface ActionItem {
  owner: string
  task: string
  due_date: string
  status: ActionStatus
}

export interface Topic {
  title: string
  notes: string
}

export interface MeetingNotes {
  language: Language
  title: string
  date: string
  duration: string
  participants: string[]
  summary: string[]
  topics: Topic[]
  decisions: string[]
  action_items: ActionItem[]
  risks_open_questions: string[]
}

export const emptyMeeting = (language: Language = 'ru'): MeetingNotes => ({
  language,
  title: '',
  date: '',
  duration: '',
  participants: [],
  summary: [],
  topics: [],
  decisions: [],
  action_items: [],
  risks_open_questions: [],
})
