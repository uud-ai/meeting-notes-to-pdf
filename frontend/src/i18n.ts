import type { ActionStatus, Language, Tone } from './types'

export type ErrorCode =
  | 'ai_not_configured'
  | 'ai_misconfigured'
  | 'ai_rate_limited'
  | 'ai_timeout'
  | 'ai_unreachable'
  | 'ai_invalid_response'
  | 'ai_content_filtered'
  | 'ai_bad_request'
  | 'ai_upstream_error'
  | 'ai_error'
  | 'pdf_error'
  | 'unsupported_file_type'
  | 'file_too_large'
  | 'document_encrypted'
  | 'document_no_text'
  | 'document_invalid'
  | 'extract_error'
  | 'rate_limited'
  | 'payload_too_large'
  | 'validation_error'
  | 'not_found'
  | 'internal_error'
  | 'network'
  | 'timeout'
  | 'unknown'

export interface Translation {
  locale: string
  pageTitle: string
  brandTag: string
  outputLanguage: string
  tone: string
  tones: Record<Tone, string>
  languages: Record<Language, string>
  step1: string
  step2: string
  inputTitle: string
  inputSub: string
  uploadFile: string
  extracting: string
  loadSample: string
  notesLabel: string
  notesPlaceholder: string
  charsSuffix: string
  clear: string
  analyze: string
  analyzing: string
  resultTitle: string
  resultSub: string
  exportPdf: string
  exporting: string
  emptyTitle: string
  emptyText: string
  fieldTitle: string
  placeholderTitle: string
  fieldDate: string
  placeholderDate: string
  fieldDuration: string
  placeholderDuration: string
  fieldParticipants: string
  placeholderParticipants: string
  fieldSummary: string
  placeholderSummary: string
  topics: string
  addTopic: string
  noTopics: string
  topic: string
  topicNotesLabel: string
  topicNotesPlaceholder: string
  deleteTopic: string
  decisions: string
  placeholderDecisions: string
  actions: string
  addAction: string
  noActions: string
  colTask: string
  colOwner: string
  colDue: string
  colStatus: string
  placeholderTask: string
  placeholderOwner: string
  placeholderDue: string
  deleteAction: string
  statuses: Record<ActionStatus, string>
  risks: string
  placeholderRisks: string
  footerLeft: string
  footerNote: string
  sampleNotes: string
  messages: {
    sampleLoaded: string
    fileLoaded: (name: string) => string
    fileTruncated: (name: string) => string
    fileReadError: string
    fileTooLarge: string
    documentTooLarge: string
    fileWrongType: string
    emptyNotes: string
    tooLong: string
    analyzeSuccess: string
    exportSuccess: string
    languageChanged: string
    draftRestored: string
  }
  errors: Record<ErrorCode, string>
  errorBoundaryTitle: string
  errorBoundaryText: string
  errorBoundaryReload: string
}

const SAMPLE_RU = `Встреча по запуску пилота мобильного приложения, 14 мая 2026, 10:00-10:45.
Участники: Анна (продукт), Илья (разработка), Мария (дизайн), Олег (маркетинг).

Обсудили готовность MVP. Бэкенд почти готов, осталось подключить оплату. Дизайн финализирован, но нужно проверить контраст на экране профиля.
Решили запускать пилот 25 мая на группе из 50 пользователей. Маркетинг подготовит письмо для пилотной группы.
Риски: задержка интеграции оплаты может сдвинуть запуск. Открытый вопрос - какую аналитику подключаем на старте (Amplitude или своя).

Задачи:
- Илья подключит оплату до 20 мая.
- Мария поправит контраст на экране профиля до 16 мая.
- Олег подготовит письмо для пилотной группы до 22 мая.
- Анна решит вопрос по аналитике до 18 мая.`

const SAMPLE_EN = `Mobile app pilot launch meeting, May 14, 2026, 10:00-10:45.
Participants: Anna (Product), Ilya (Engineering), Maria (Design), Oleg (Marketing).

Discussed MVP readiness. The backend is almost ready, payments integration is left. Design is finalized, but profile screen contrast needs a check.
Decided to launch the pilot on May 25 for a group of 50 users. Marketing will prepare an email for the pilot group.
Risks: a delay in payments integration may shift the launch. Open question: which analytics tool to use at launch (Amplitude or in-house).

Action items:
- Ilya connects payments by May 20.
- Maria fixes profile screen contrast by May 16.
- Oleg prepares the pilot group email by May 22.
- Anna decides on analytics by May 18.`

const ru: Translation = {
  locale: 'ru-RU',
  pageTitle: 'Заметки встречи → PDF',
  brandTag: 'Структурируйте заметки со встреч с помощью ИИ',
  outputLanguage: 'Язык документа',
  tone: 'Тон резюме',
  tones: { professional: 'Деловой', friendly: 'Дружелюбный', concise: 'Краткий' },
  languages: { ru: 'Русский', en: 'English' },
  step1: 'Шаг 1',
  step2: 'Шаг 2',
  inputTitle: 'Исходные заметки',
  inputSub: 'Вставьте текст со встречи или загрузите файл .txt, .md, .docx или .pdf.',
  uploadFile: 'Загрузить файл',
  extracting: 'Извлекаю текст...',
  loadSample: 'Пример',
  notesLabel: 'Текст заметок',
  notesPlaceholder:
    'Например: Встреча по запуску проекта, 14 мая. Участники: Анна, Илья...\n\nОбсудили...\nРешили...\nЗадачи: ...',
  charsSuffix: 'символов',
  clear: 'Очистить',
  analyze: 'Структурировать с ИИ',
  analyzing: 'Структурирую...',
  resultTitle: 'Структурированный результат',
  resultSub: 'Проверьте и отредактируйте поля перед экспортом в PDF.',
  exportPdf: 'Скачать PDF',
  exporting: 'Создаю PDF...',
  emptyTitle: 'Пока пусто',
  emptyText:
    'Добавьте заметки слева и нажмите «Структурировать с ИИ». Здесь появится аккуратная структура, которую можно отредактировать и экспортировать в PDF.',
  fieldTitle: 'Название встречи',
  placeholderTitle: 'Например: Еженедельный синк команды',
  fieldDate: 'Дата',
  placeholderDate: '2026-05-14',
  fieldDuration: 'Длительность',
  placeholderDuration: '45 минут',
  fieldParticipants: 'Участники (через запятую)',
  placeholderParticipants: 'Анна, Илья, Мария',
  fieldSummary: 'Краткое резюме (по одному пункту на строку)',
  placeholderSummary: 'Ключевые итоги встречи...',
  topics: 'Обсуждённые темы',
  addTopic: '+ Добавить тему',
  noTopics: 'Темы не добавлены.',
  topic: 'Тема',
  topicNotesLabel: 'Заметки по теме',
  topicNotesPlaceholder: 'Краткие заметки по теме...',
  deleteTopic: 'Удалить тему',
  decisions: 'Принятые решения (по одному на строку)',
  placeholderDecisions: 'Что решили...',
  actions: 'Задачи и следующие шаги',
  addAction: '+ Добавить задачу',
  noActions: 'Задач нет. Добавьте вручную или сгенерируйте из заметок.',
  colTask: 'Задача',
  colOwner: 'Ответственный',
  colDue: 'Срок',
  colStatus: 'Статус',
  placeholderTask: 'Что сделать',
  placeholderOwner: 'Кто',
  placeholderDue: 'Срок',
  deleteAction: 'Удалить задачу',
  statuses: { Open: 'Открыта', 'In progress': 'В работе', Done: 'Готово' },
  risks: 'Риски и открытые вопросы (по одному на строку)',
  placeholderRisks: 'Риски, блокеры, открытые вопросы...',
  footerLeft: 'ИИ-структурирование заметок и экспорт в PDF',
  footerNote: 'Ключ API хранится на сервере и не передаётся в браузер',
  sampleNotes: SAMPLE_RU,
  messages: {
    sampleLoaded: 'Пример заметок загружен. Нажмите «Структурировать с ИИ».',
    fileLoaded: (name) => `Файл «${name}» загружен.`,
    fileTruncated: (name) =>
      `Файл «${name}» загружен. Текст обрезан до 60 000 символов.`,
    fileReadError: 'Не удалось прочитать файл.',
    fileTooLarge: 'Файл слишком большой (максимум 512 КБ).',
    documentTooLarge: 'Документ слишком большой (максимум 5 МБ).',
    fileWrongType: 'Поддерживаются файлы .txt, .md, .docx и .pdf.',
    emptyNotes: 'Вставьте заметки со встречи перед обработкой.',
    tooLong: 'Текст слишком длинный: максимум 60 000 символов.',
    analyzeSuccess:
      'Готово. Проверьте структуру, при необходимости отредактируйте и скачайте PDF.',
    exportSuccess: 'PDF сформирован и скачан.',
    languageChanged:
      'Язык документа изменён. Структурируйте заметки заново, чтобы перевести содержимое.',
    draftRestored: 'Черновик восстановлен.',
  },
  errors: {
    ai_not_configured:
      'Сервис ИИ не настроен на сервере. Обратитесь к администратору.',
    ai_misconfigured:
      'Сервис ИИ настроен некорректно. Обратитесь к администратору.',
    ai_rate_limited:
      'Сервис ИИ перегружен. Повторите попытку через несколько секунд.',
    ai_timeout: 'Сервис ИИ не ответил вовремя. Попробуйте ещё раз.',
    ai_unreachable: 'Не удалось связаться с сервисом ИИ. Попробуйте позже.',
    ai_invalid_response:
      'ИИ вернул некорректный ответ. Попробуйте ещё раз или упростите заметки.',
    ai_content_filtered:
      'Провайдер ИИ отклонил запрос из-за фильтра контента.',
    ai_bad_request:
      'Провайдер ИИ отклонил запрос. Возможно, заметки слишком длинные для выбранной модели.',
    ai_upstream_error: 'Сервис ИИ вернул ошибку. Попробуйте позже.',
    ai_error: 'Не удалось обработать заметки. Попробуйте позже.',
    pdf_error: 'Не удалось сформировать PDF. Попробуйте ещё раз.',
    unsupported_file_type: 'Этот тип файла не поддерживается. Загрузите .docx или .pdf.',
    file_too_large: 'Документ слишком большой (максимум 5 МБ).',
    document_encrypted:
      'Документ защищён паролем. Снимите пароль и попробуйте снова.',
    document_no_text:
      'В документе не найден текст. Если это скан PDF, вставьте текст вручную.',
    document_invalid:
      'Не удалось прочитать документ. Возможно, он повреждён или имеет неподдерживаемый формат.',
    extract_error: 'Не удалось извлечь текст из документа. Попробуйте ещё раз.',
    rate_limited: 'Слишком много запросов. Подождите немного и повторите.',
    payload_too_large: 'Слишком большой объём данных.',
    validation_error: 'Проверьте корректность введённых данных.',
    not_found: 'Сервис недоступен. Обновите страницу и попробуйте снова.',
    internal_error: 'Внутренняя ошибка сервера. Попробуйте позже.',
    network: 'Нет соединения с сервером. Проверьте подключение и повторите.',
    timeout: 'Превышено время ожидания ответа сервера. Попробуйте ещё раз.',
    unknown: 'Что-то пошло не так. Попробуйте ещё раз.',
  },
  errorBoundaryTitle: 'Что-то пошло не так',
  errorBoundaryText:
    'Произошла непредвиденная ошибка. Перезагрузите страницу, чтобы продолжить.',
  errorBoundaryReload: 'Перезагрузить',
}

const en: Translation = {
  locale: 'en-US',
  pageTitle: 'Meeting Notes → PDF',
  brandTag: 'Turn raw meeting notes into a structured document with AI',
  outputLanguage: 'Document language',
  tone: 'Summary tone',
  tones: { professional: 'Professional', friendly: 'Friendly', concise: 'Concise' },
  languages: { ru: 'Русский', en: 'English' },
  step1: 'Step 1',
  step2: 'Step 2',
  inputTitle: 'Raw notes',
  inputSub: 'Paste the meeting text or upload a .txt, .md, .docx or .pdf file.',
  uploadFile: 'Upload file',
  extracting: 'Extracting text...',
  loadSample: 'Sample',
  notesLabel: 'Notes text',
  notesPlaceholder:
    'For example: Project kickoff meeting, May 14. Participants: Anna, Ilya...\n\nDiscussed...\nDecided...\nAction items: ...',
  charsSuffix: 'characters',
  clear: 'Clear',
  analyze: 'Structure with AI',
  analyzing: 'Structuring...',
  resultTitle: 'Structured result',
  resultSub: 'Review and edit the fields before exporting to PDF.',
  exportPdf: 'Download PDF',
  exporting: 'Creating PDF...',
  emptyTitle: 'Nothing here yet',
  emptyText:
    'Add notes on the left and click “Structure with AI”. A clean, editable structure will appear here, ready to be exported to PDF.',
  fieldTitle: 'Meeting title',
  placeholderTitle: 'For example: Weekly team sync',
  fieldDate: 'Date',
  placeholderDate: '2026-05-14',
  fieldDuration: 'Duration',
  placeholderDuration: '45 minutes',
  fieldParticipants: 'Participants (comma-separated)',
  placeholderParticipants: 'Anna, Ilya, Maria',
  fieldSummary: 'Summary (one bullet per line)',
  placeholderSummary: 'Key takeaways of the meeting...',
  topics: 'Topics discussed',
  addTopic: '+ Add topic',
  noTopics: 'No topics added.',
  topic: 'Topic',
  topicNotesLabel: 'Topic notes',
  topicNotesPlaceholder: 'Short notes on the topic...',
  deleteTopic: 'Delete topic',
  decisions: 'Decisions (one per line)',
  placeholderDecisions: 'What was decided...',
  actions: 'Action items & next steps',
  addAction: '+ Add task',
  noActions: 'No action items. Add them manually or generate from the notes.',
  colTask: 'Task',
  colOwner: 'Owner',
  colDue: 'Due',
  colStatus: 'Status',
  placeholderTask: 'What to do',
  placeholderOwner: 'Who',
  placeholderDue: 'Due date',
  deleteAction: 'Delete task',
  statuses: { Open: 'Open', 'In progress': 'In progress', Done: 'Done' },
  risks: 'Risks & open questions (one per line)',
  placeholderRisks: 'Risks, blockers, open questions...',
  footerLeft: 'AI-powered meeting notes & PDF export',
  footerNote: 'The API key is stored on the server and never exposed to the browser',
  sampleNotes: SAMPLE_EN,
  messages: {
    sampleLoaded: 'Sample notes loaded. Click “Structure with AI”.',
    fileLoaded: (name) => `File “${name}” loaded.`,
    fileTruncated: (name) =>
      `File “${name}” loaded. Text was truncated to 60,000 characters.`,
    fileReadError: 'Could not read the file.',
    fileTooLarge: 'The file is too large (512 KB maximum).',
    documentTooLarge: 'The document is too large (5 MB maximum).',
    fileWrongType: 'Only .txt, .md, .docx and .pdf files are supported.',
    emptyNotes: 'Paste meeting notes before processing.',
    tooLong: 'The text is too long: 60,000 characters maximum.',
    analyzeSuccess:
      'Done. Review the structure, edit if needed, and download the PDF.',
    exportSuccess: 'PDF generated and downloaded.',
    languageChanged:
      'Document language changed. Re-run the analysis to translate the content.',
    draftRestored: 'Draft restored.',
  },
  errors: {
    ai_not_configured:
      'The AI service is not configured on the server. Please contact the administrator.',
    ai_misconfigured:
      'The AI service is misconfigured on the server. Please contact the administrator.',
    ai_rate_limited:
      'The AI provider is rate limiting requests. Please try again in a few seconds.',
    ai_timeout: 'The AI provider did not respond in time. Please try again.',
    ai_unreachable: 'Could not reach the AI provider. Please try again later.',
    ai_invalid_response:
      'The AI returned an invalid response. Please try again or simplify the notes.',
    ai_content_filtered:
      'The AI provider declined the request due to its content policy.',
    ai_bad_request:
      'The AI provider rejected the request. The notes may be too long for the selected model.',
    ai_upstream_error: 'The AI provider returned an error. Please try again later.',
    ai_error: 'Could not process the notes. Please try again later.',
    pdf_error: 'Could not generate the PDF. Please try again.',
    unsupported_file_type: 'This file type is not supported. Upload a .docx or .pdf file.',
    file_too_large: 'The document is too large (5 MB maximum).',
    document_encrypted:
      'The document is password-protected. Remove the password and try again.',
    document_no_text:
      'No readable text was found in the document. If it is a scanned PDF, paste the text manually.',
    document_invalid:
      'Could not read the document. It may be damaged or use an unsupported format.',
    extract_error: 'Could not extract text from the document. Please try again.',
    rate_limited: 'Too many requests. Please wait a moment and try again.',
    payload_too_large: 'The request payload is too large.',
    validation_error: 'Please check the entered data.',
    not_found: 'The service is unavailable. Refresh the page and try again.',
    internal_error: 'Internal server error. Please try again later.',
    network: 'No connection to the server. Check your connection and try again.',
    timeout: 'The server took too long to respond. Please try again.',
    unknown: 'Something went wrong. Please try again.',
  },
  errorBoundaryTitle: 'Something went wrong',
  errorBoundaryText: 'An unexpected error occurred. Reload the page to continue.',
  errorBoundaryReload: 'Reload',
}

export const translations: Record<Language, Translation> = { ru, en }

export function getTranslations(language: Language): Translation {
  return translations[language]
}
