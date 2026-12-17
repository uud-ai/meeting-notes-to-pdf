export interface ActionItem {
  owner: string
  task: string
  due_date: string
  status: string
}

export interface Topic {
  title: string
  notes: string
}

export interface MeetingNotes {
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

export const emptyMeeting = (): MeetingNotes => ({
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
