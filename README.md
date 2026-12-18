# Meeting Notes → PDF (AI)

Веб-приложение, которое превращает «сырые» заметки со встреч в структурированный документ и экспортирует его в аккуратный PDF.

## Возможности

- Приём заметок: вставка текста или загрузка `.txt` / `.md` (до 512 КБ, поддержка UTF-8, Windows-1251 и UTF-16), а также `.docx` / `.pdf` (до 5 МБ; текст извлекается на сервере, без OCR для сканов; устаревший `.doc` не поддерживается).
- Структурирование через любой OpenAI-совместимый API: название, дата, длительность, участники, резюме, темы, решения, задачи (ответственный, срок, статус), риски и открытые вопросы.
- Выбор языка документа (русский / английский) и тона резюме (деловой, дружелюбный, краткий). Интерфейс полностью локализован на оба языка.
- Редактирование результата в UI перед экспортом: темы, задачи, статусы, списки.
- Экспорт в PDF: кириллица и латиница, нумерация страниц, таблица задач, локализованные подписи.
- Черновик автоматически сохраняется в `localStorage` и восстанавливается после перезагрузки.
- Структурированные ошибки API с кодами и `request_id`, понятные сообщения в UI, таймауты запросов.
- Защита от злоупотреблений: лимиты запросов на IP, ограничение размера тела запроса, security-заголовки и CSP.

## Стек

- **Backend:** Python 3.10+, FastAPI, Pydantic v2 + pydantic-settings, OpenAI Python SDK, ReportLab, pypdf + python-multipart (извлечение текста из PDF/DOCX)
- **Frontend:** React 18, TypeScript, Vite 6, self-hosted шрифт Manrope (`@fontsource/manrope`)
- **PDF:** ReportLab + встроенные шрифты DejaVu Sans (не требуют системных библиотек, работают на Windows/Linux/macOS и в Docker)
- **AI:** любой OpenAI-совместимый endpoint (Google Gemini, OpenAI, DeepSeek, OpenRouter, локальные модели)

## Структура проекта

```text
meeting-notes-to-pdf/
  backend/
    app/
      main.py              # FastAPI app, роуты, SPA, обработчики ошибок
      config.py            # Настройки (env + backend/.env)
      schemas.py           # Pydantic-схемы, лимиты, нормализация
      errors.py            # AppError и формат ошибок
      middleware.py        # Request-ID, security-заголовки, лимит тела, 500 JSON
      ratelimit.py         # Sliding-window rate limiter
      services/
        llm.py             # Запрос к LLM, ретраи, нормализация, маппинг ошибок
        pdf.py             # Генерация PDF (ReportLab)
        documents.py       # Извлечение текста из .docx/.pdf (лимиты, защита от zip-бомб)
      static/fonts/        # DejaVu Sans (TTF) + лицензия
    tests/                 # pytest: API, LLM, PDF, документы, схемы, rate limit
    requirements.txt       # runtime-зависимости (закреплённые версии)
    requirements-dev.txt   # + pytest, httpx, ruff
    pyproject.toml         # Конфигурация pytest и ruff
    .env.example
  frontend/
    public/favicon.svg
    src/
      App.tsx              # UI
      api.ts               # HTTP-клиент, ApiError, таймауты
      i18n.ts              # Переводы RU/EN и сообщения об ошибках
      types.ts             # Типы данных
      ErrorBoundary.tsx    # Fallback при ошибке рендера
      styles.css
    index.html
    package.json
    vite.config.ts
  Dockerfile               # Multi-stage: сборка фронтенда + Python runtime
  docker-compose.yml
  .github/workflows/ci.yml # Lint, тесты, сборка фронтенда и Docker-образа
  README.md
```

## Быстрый старт (Docker, рекомендуется)

1. Создайте файл окружения и укажите ключ:

   ```powershell
   Copy-Item backend\.env.example backend\.env
   # откройте backend\.env и заполните OPENAI_API_KEY
   ```

2. Соберите и запустите:

   ```bash
   docker compose up --build -d
   ```

3. Откройте http://localhost:8000 — backend отдаёт собранный фронтенд и API с одного origin.

Проверка готовности: `GET http://localhost:8000/api/ready` (вернёт `200`, если ключ ИИ настроен; `frontend_built` покажет, найден ли фронтенд). `GET /api/health` — liveness-проверка для контейнера.

Остановить: `docker compose down`.

## Провайдеры ИИ

Приложению нужен любой OpenAI-совместимый endpoint `chat/completions`; он задаётся переменными `OPENAI_API_KEY`, `OPENAI_BASE_URL` и `OPENAI_MODEL` в `backend/.env`.

| Провайдер | `OPENAI_BASE_URL` | `OPENAI_MODEL` (пример) |
|---|---|---|
| Google Gemini (AI Studio) | `https://generativelanguage.googleapis.com/v1beta/openai/` | `gemini-3.5-flash-lite` |
| OpenAI | `https://api.openai.com/v1` | `gpt-4o-mini` |
| DeepSeek | `https://api.deepseek.com/v1` | `deepseek-chat` |
| OpenRouter | `https://openrouter.ai/api/v1` | `openai/gpt-4o-mini` |

### Ключ Google Gemini (AI Studio)

1. Откройте https://aistudio.google.com/apikey и войдите в Google-аккаунт (при первом входе примите условия использования).
2. Нажмите **Create API key** — AI Studio создаст проект и ключ (для нового аккаунта автоматически, для существующего выберите проект или создайте новый).
3. Скопируйте ключ и вставьте его в `backend/.env`:

   ```env
   OPENAI_API_KEY=<ваш ключ>
   OPENAI_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/
   OPENAI_MODEL=gemini-3.5-flash-lite
   ```

   `backend/.env` в `.gitignore` и читается только сервером — ключ не попадает в браузер и репозиторий.
4. Новые ключи (с 28.05.2026) создаются как authorization keys и могут активироваться до минуты: если сразу после создания приходит `401 UNAUTHENTICATED`, подождите ~1 минуту и повторите.
5. Проверьте готовность: `GET /api/ready` → `200` и `"ai_configured": true`, затем структурируйте пробные заметки в UI.

`gemini-3.5-flash-lite` — самая быстрая и дешёвая модель с минимальным «размышлением», её достаточно для структурирования заметок. Для более сложных случаев можно указать `gemini-4-hydrogen` или `gemini-3.8-flash`; если модель тратит много токенов на reasoning, увеличьте `OPENAI_MAX_OUTPUT_TOKENS` (например, до `16000`), чтобы ответ не обрезался. У Gemini API есть бесплатный тариф с ограничениями по частоте запросов; при нехватке лимитов подключите биллинг в Google Cloud.

## Локальная разработка

Требования: Python 3.10+ (проверено на 3.14), Node.js 20+ (проверено на 22/26).

### Backend

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
Copy-Item .env.example .env   # заполните OPENAI_API_KEY
uvicorn app.main:app --reload --port 8000
```

Проверка: http://127.0.0.1:8000/api/health и http://127.0.0.1:8000/api/docs (в режиме разработки).

### Frontend

Во втором терминале:

```powershell
cd frontend
npm install
npm run dev
```

Откройте http://localhost:5173. Vite проксирует `/api/*` на `http://127.0.0.1:8000`.

### Один сервер без Docker

```powershell
cd frontend
npm run build          # создаст frontend/dist
cd ..\backend
uvicorn app.main:app --port 8000
```

Backend автоматически находит `frontend/dist` и раздаёт SPA (с fallback на `index.html`, кроме `/api/*` и отсутствующих файлов). Путь можно переопределить переменной `FRONTEND_DIST`.

## Как пользоваться

1. Вставьте текст со встречи или загрузите `.txt`/`.md`/`.docx`/`.pdf` (для Word и PDF текст извлекается на сервере; сканы без текстового слоя не распознаются).
2. Выберите язык документа и тон резюме, нажмите **«Структурировать с ИИ»**.
3. Проверьте и при необходимости отредактируйте поля (особенно задачи).
4. Нажмите **«Скачать PDF»**.

## API

Все ответы с ошибками имеют единый формат:

```json
{
  "error": {
    "code": "validation_error",
    "message": "Request validation failed.",
    "request_id": "a1b2c3d4e5f60718",
    "fields": [{ "field": "notes", "message": "String should have at most 60000 characters" }]
  }
}
```

`X-Request-ID` можно передать в запросе (будет возвращён в ответе и в теле ошибки) или получить сгенерированный в ответе.

### Эндпоинты

| Метод | Путь | Назначение |
|---|---|---|
| `GET` | `/api/health` | Liveness: `{"status": "ok", "version": "2.0.0"}` |
| `GET` | `/api/ready` | Readiness: `200` если настроен ИИ, иначе `503`; поле `checks` содержит `ai_configured` и `frontend_built` |
| `POST` | `/api/analyze` | Структурирование заметок через LLM |
| `POST` | `/api/extract` | Извлечение текста из загруженного `.docx` или `.pdf` (multipart/form-data, поле `file`) |
| `POST` | `/api/export/pdf` | Генерация PDF из структурированных данных |
| `GET` | `/api/docs` | Swagger UI (в development; в production отключён по умолчанию) |
| `GET` | `/api/openapi.json` | OpenAPI-схема (там же, где docs) |

#### `POST /api/analyze`

```json
{
  "notes": "текст заметок (1–60 000 символов)",
  "language": "ru",
  "tone": "professional"
}
```

`language`: `ru` | `en` (значения вида `ru-RU` нормализуются). `tone`: `professional` | `friendly` | `concise`.

Ответ `200`:

```json
{
  "data": {
    "language": "ru",
    "title": "Запуск пилота мобильного приложения",
    "date": "2026-05-14",
    "duration": "45 минут",
    "participants": ["Анна (продукт)", "Илья (разработка)"],
    "summary": ["Бэкенд почти готов"],
    "topics": [{ "title": "Готовность MVP", "notes": "Осталось подключить оплату." }],
    "decisions": ["Запустить пилот 25 мая"],
    "action_items": [
      { "owner": "Илья", "task": "Подключить оплату", "due_date": "20 мая", "status": "In progress" }
    ],
    "risks_open_questions": ["Задержка интеграции оплаты может сдвинуть запуск"]
  }
}
```

Статусы задач нормализуются к `Open` / `In progress` / `Done` (понимаются также `open`, `in_progress`, `в работе`, `done`, `completed`, `выполнено` и т.п.). Ответ модели очищается от лишних полей, дубликатов и чрезмерно длинных значений.

#### `POST /api/extract`

Загрузка файла в `multipart/form-data`, поле `file` (обязательно). Поддерживаются форматы `.docx` (Word 2007+, OOXML) и `.pdf`; устаревший `.doc` и пароль-защищённые файлы отклоняются. Размер файла — до `MAX_DOCUMENT_BYTES` (по умолчанию 5 МБ).

Ответ `200`:

```json
{
  "data": {
    "text": "извлечённый текст (до 60 000 символов)",
    "truncated": false
  }
}
```

`truncated: true` означает, что текст документа был обрезан до лимита заметок (60 000 символов). Ответ отдаётся с `Cache-Control: no-store`. Для DOCX проверяются лимиты числа записей и распакованного размера, XML с `DOCTYPE`/сущностями отклоняется; для PDF — лимит страниц и отсутствие текстового слоя (сканы возвращают `document_no_text`).

#### `POST /api/export/pdf`

```json
{ "data": { "...MeetingNotes..." } }
```

Ответ `200`: `application/pdf`, `Content-Disposition: attachment; filename="meeting-notes_YYYY-MM-DD.pdf"` (имя всегда ASCII), `Cache-Control: no-store`.

### Коды ошибок

| HTTP | `code` | Когда возникает |
|---|---|---|
| 422 | `validation_error` | Некорректный JSON или поля (в `fields` — список проблем) |
| 429 | `rate_limited` | Превышен лимит запросов к API (заголовок `Retry-After`) |
| 413 | `payload_too_large` | Тело запроса больше `MAX_REQUEST_BYTES` |
| 415 | `unsupported_file_type` | Файл не `.docx` и не `.pdf` (например, устаревший `.doc`) |
| 413 | `file_too_large` | Файл больше `MAX_DOCUMENT_BYTES` |
| 422 | `document_encrypted` | Документ защищён паролем (PDF/DOCX) или это legacy `.doc` с расширением `.docx` |
| 422 | `document_no_text` | В документе нет читаемого текста (пустой файл или скан PDF без OCR) |
| 422 | `document_invalid` | Повреждённый или неподдерживаемый файл |
| 500 | `extract_error` | Непредвиденная ошибка извлечения текста (детали не возвращаются) |
| 503 | `ai_not_configured` | Не задан или placeholder `OPENAI_API_KEY` |
| 503 | `ai_misconfigured` | Провайдер отклонил ключ (401/403 и 400 с невалидным ключом, например у Gemini) или модель не найдена (404) |
| 429 | `ai_rate_limited` | Провайдер ИИ ограничил частоту запросов |
| 504 | `ai_timeout` | Провайдер ИИ не ответил вовремя |
| 502 | `ai_unreachable` | Нет сетевого соединения с провайдером |
| 502 | `ai_bad_request` | Провайдер отклонил запрос (например, превышен контекст) |
| 502 | `ai_invalid_response` | Модель вернула невалидный JSON/структуру после повторной попытки |
| 422 | `ai_content_filtered` | Запрос отклонён content-filter провайдера |
| 502 | `ai_upstream_error` | Прочие 5xx/ошибки статуса провайдера |
| 502 | `ai_error` | Непредвиденная ошибка обработки |
| 500 | `pdf_error` | Ошибка генерации PDF |
| 404 | `not_found` | Неизвестный API-маршрут или отсутствующий статический файл |
| 405 | `method_not_allowed` | Неподдерживаемый метод |
| 500 | `internal_error` | Необработанное исключение (детали не утекают клиенту, пишутся в лог) |

## Конфигурация

Переменные окружения читаются из окружения и `backend/.env` (см. `backend/.env.example`).

| Переменная | По умолчанию | Назначение |
|---|---|---|
| `OPENAI_API_KEY` | — | Ключ API провайдера (обязателен для работы ИИ; для Gemini — https://aistudio.google.com/apikey) |
| `OPENAI_BASE_URL` | `https://api.openai.com/v1` | Базовый URL OpenAI-совместимого API (для Gemini — `https://generativelanguage.googleapis.com/v1beta/openai/`) |
| `OPENAI_MODEL` | `gpt-4o-mini` | Модель (для Gemini — например, `gemini-3.5-flash-lite`) |
| `OPENAI_TIMEOUT_SECONDS` | `60` | Таймаут запроса к провайдеру (1–600) |
| `OPENAI_MAX_RETRIES` | `1` | Повторы на уровне HTTP-клиента OpenAI |
| `OPENAI_MAX_OUTPUT_TOKENS` | `8000` | Лимит токенов ответа |
| `OPENAI_TEMPERATURE` | `0.2` | Температура (0–2) |
| `OPENAI_JSON_MODE` | `true` | Использовать `response_format={"type":"json_object"}`; при отказе провайдера автоматически отключается |
| `OPENAI_TOKEN_PARAM` | `max_tokens` | `max_tokens` или `max_completion_tokens` (для моделей, требующих второй вариант) |
| `ENVIRONMENT` | `development` | `development` / `production` / `test` |
| `LOG_LEVEL` | `INFO` | Уровень логирования |
| `ENABLE_DOCS` | авто | `/api/docs`: включено вне production, выключено в production; можно задать `true`/`false` явно |
| `CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Разрешённые origin через запятую (нужно только при раздельном хостинге; пустое значение отключает CORS) |
| `FRONTEND_ORIGIN` | — | Устаревшее; добавляется к `CORS_ORIGINS` |
| `RATE_LIMIT_ANALYZE_PER_MINUTE` | `10` | Лимит `/api/analyze` на IP в минуту (`0` — отключить) |
| `RATE_LIMIT_EXPORT_PER_MINUTE` | `30` | Лимит `/api/export/pdf` на IP в минуту (`0` — отключить) |
| `RATE_LIMIT_EXTRACT_PER_MINUTE` | `20` | Лимит `/api/extract` на IP в минуту (`0` — отключить) |
| `MAX_REQUEST_BYTES` | `6291456` (6 МБ) | Максимальный размер тела запроса (должен быть больше `MAX_DOCUMENT_BYTES` с запасом на multipart) |
| `MAX_DOCUMENT_BYTES` | `5242880` (5 МБ) | Максимальный размер загружаемого `.docx`/`.pdf` (1 КБ–50 МБ) |
| `FRONTEND_DIST` | `frontend/dist` | Путь к собранному фронтенду (в Docker — `/app/frontend_dist`) |
| `PORT` | `8000` | Порт uvicorn в Docker-образе |
| `WEB_CONCURRENCY` | `1` | Число worker-процессов uvicorn в Docker-образе |
| `TRUST_PROXY_HEADERS` | `true` | Брать IP клиента из `CF-Connecting-IP` (Cloudflare/Render) или последнего значения `X-Forwarded-For` (nginx/Caddy/Traefik), а схему — из `X-Forwarded-Proto`. Отключите, если приложение доступно напрямую |

## Тесты и линтер

```powershell
cd backend
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m pytest
```

Тесты не обращаются к реальному LLM: клиент подменяется фейками, проверяются ретраи, fallback JSON-режима, маппинг ошибок провайдера, нормализация, PDF (кириллица, экранирование разметки, многостраничность, имя файла), извлечение текста из DOCX/PDF (кириллица, таблицы, пароль, повреждённые и пустые файлы, лимиты, zip-бомбы/DTD), валидация, rate limit, security-заголовки, CORS, SPA и защита от path traversal.

```powershell
cd frontend
npm run typecheck
npm run build
```

CI (`.github/workflows/ci.yml`) запускает `ruff`, `pytest`, `tsc`, сборку фронтенда и сборку Docker-образа.

## Заметки для продакшена

- **Один origin.** В продакшене backend раздаёт собранный фронтенд и API с одного домена; CORS для этого не нужен. Если фронтенд хостится отдельно, задайте `CORS_ORIGINS`.
- **Обратный прокси и HTTPS.** Ставьте приложение за nginx/Caddy/Traefik с TLS (или Render). Заголовки прокси обрабатываются в приложении: IP клиента для rate limit берётся из `CF-Connecting-IP` (Cloudflare/Render) или последнего (добавленного прокси) значения `X-Forwarded-For`, поэтому подмена заголовка клиентом не обходит лимит; `X-Forwarded-Proto: https` включает HSTS. Если контейнер доступен напрямую, без прокси, установите `TRUST_PROXY_HEADERS=false`.
- **Rate limiting.** Встроенный лимитер хранит счётчики в памяти процесса. Он защищает от случайных всплесков, но при нескольких репликах или `WEB_CONCURRENCY > 1` лимиты умножаются на число процессов. Для строгой защиты используйте лимиты на уровне reverse proxy / API gateway.
- **Секреты.** `OPENAI_API_KEY` используется только на сервере и никогда не попадает в браузер. Не коммитьте `backend/.env`.
- **Health-check.** Liveness — `/api/health` (используется в `HEALTHCHECK` образа). Readiness — `/api/ready`: возвращает `503`, пока не настроен ключ ИИ, поэтому не стоит вешать на него рестарт контейнера.
- **Заголовки безопасности.** Все ответы получают `X-Content-Type-Options`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`, `Cross-Origin-Opener-Policy`. SPA отдаётся со строгим `Content-Security-Policy` без внешних источников (шрифты и скрипты — только с собственного origin). Исключение — `/api/docs` (Swagger UI), которому разрешены ассеты jsDelivr; в production документация по умолчанию отключена.
- **Ограничения ввода.** 60 000 символов на заметки, 6 МБ на тело запроса (настраивается), 512 КБ на текстовый файл и 5 МБ на `.docx`/`.pdf` в UI (те же серверные лимиты `MAX_DOCUMENT_BYTES`); списки и длины полей ограничены в `schemas.py` и обрезаются при нормализации ответа LLM.
- **Загрузка документов.** Извлечение текста выполняется на сервере: DOCX разбирается через `zipfile` + XML без разрешения DTD/сущностей с лимитами на число записей (2000) и распакованный объём (50 МБ, `word/document.xml` — 20 МБ); PDF — через `pypdf` с лимитом 300 страниц. Пароль-защищённые и legacy OLE-документы отклоняются, OCR для сканов не выполняется. Запросы к `/api/extract` ограничены отдельным rate limit.
- **Надёжность LLM.** Невалидный JSON или обрезанный ответ (`finish_reason=length`) приводят к одной повторной попытке с уточняющей инструкцией; заметки передаются модели как недоверенные данные с защитой от prompt injection. Если провайдер не поддерживает `response_format=json_object`, сервис автоматически переключается на обычный режим и запоминает это.
- **PDF без системных зависимостей.** Шрифты DejaVu Sans лежат в `backend/app/static/fonts`, поэтому генерация работает одинаково на Windows, Linux и в slim-образе Docker. Пользовательский текст экранируется перед вставкой в разметку.
- **Логи.** Каждый запрос логируется с методом, путём, статусом, длительностью и `request_id`; текст исключений и секреты клиенту не возвращаются.
