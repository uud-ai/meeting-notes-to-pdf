# Meeting Notes → PDF (AI)

Веб-приложение, которое превращает «сырые» заметки со встреч в структурированный документ и экспортирует его в PDF.

## Что делает
- Принимает заметки (вставка текста или загрузка `.txt`/`.md`).
- С помощью LLM (OpenAI-совместимый API) извлекает структуру:
  - название, дата, участники
  - краткое резюме
  - обсуждённые темы
  - принятые решения
  - задачи / следующие шаги (ответственный, срок, статус)
  - риски и открытые вопросы
- Даёт отредактировать результат в UI.
- Экспортирует аккуратный PDF.

## Стек
- **Backend:** Python, FastAPI, Pydantic, Jinja2, WeasyPrint
- **Frontend:** React + Vite + TypeScript
- **AI:** любой OpenAI-совместимый endpoint (OpenAI, Azure OpenAI-compatible gateway, локальные шлюзы и т.п.)

## Структура проекта
```text
meeting-notes-to-pdf/
  backend/
    app/
      main.py              # FastAPI app и эндпоинты
      schemas.py           # Pydantic-схемы
      services/
        llm.py             # Обработка заметок через LLM
        pdf.py             # Рендер HTML -> PDF
      templates/
        meeting.html       # Шаблон PDF
      static/
        styles.css         # Стили PDF
    requirements.txt
    .env.example
  frontend/
    src/
      App.tsx              # UI
      api.ts               # Запросы к backend
      types.ts
      styles.css
    package.json
    vite.config.ts
  README.md
```

## Требования
- Python 3.10+ (рекомендуется 3.11)
- Node.js 18+ (рекомендуется 20+)
- Ключ/доступ к OpenAI-совместимому API

> **Примечание по WeasyPrint (Windows):** WeasyPrint использует системные библиотеки (Pango/Cairo). На Windows чаще всего самый простой путь — установить GTK runtime для WeasyPrint. См. официальную инструкцию: https://doc.courtbouillon.org/weasyprint/stable/first_steps.html#windows  
> Если WeasyPrint не установлен корректно, backend запустится, но экспорт PDF вернёт ошибку с деталями.

## Настройка и запуск

### 1. Backend
Откройте терминал в папке `backend`:

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
```

Создайте файл `backend/.env` на основе примера:

```powershell
Copy-Item .env.example .env
```

Заполните `.env`:

```env
OPENAI_API_KEY=your_api_key_here
OPENAI_BASE_URL=https://api.openai.com/v1
OPENAI_MODEL=gpt-4o-mini
FRONTEND_ORIGIN=http://localhost:5173
```

Запустите backend:

```powershell
uvicorn app.main:app --reload --port 8000
```

Проверка: http://127.0.0.1:8000/api/health

### 2. Frontend
Во втором терминале:

```powershell
cd frontend
npm install
npm run dev
```

Откройте в браузере: http://localhost:5173

Vite проксирует запросы `/api/*` на backend (`http://127.0.0.1:8000`).

## Как пользоваться
1. Вставьте заметки со встречи (или загрузите `.txt`/`.md`).
2. Нажмите **«Структурировать с ИИ»**.
3. Проверьте и при необходимости отредактируйте поля (особенно action items).
4. Нажмите **«Скачать PDF»**.

## API (backend)
- `GET /api/health` — проверка статуса
- `POST /api/analyze` — структурирование заметок
  ```json
  {
    "notes": "текст заметок...",
    "language": "ru",
    "tone": "professional"
  }
  ```
- `POST /api/export/pdf` — генерация PDF из структурированных данных
  ```json
  {
    "data": { "...MeetingNotes..." }
  }
  ```

## Конфигурация
Переменные окружения (`backend/.env`):

| Переменная | Назначение | Пример |
|---|---|---|
| `OPENAI_API_KEY` | Ключ API (обязательно) | `sk-...` |
| `OPENAI_BASE_URL` | Базовый URL OpenAI-совместимого API | `https://api.openai.com/v1` |
| `OPENAI_MODEL` | Модель | `gpt-4o-mini` |
| `FRONTEND_ORIGIN` | Origin фронтенда для CORS | `http://localhost:5173` |

## Замечания
- Ключ API используется только на backend и не передаётся в браузер.
- Если модель вернёт невалидный JSON, backend делает одну повторную попытку с уточняющей инструкцией.
- Для кириллицы в PDF используется шрифт семейства DejaVu/Noto/Arial (системный fallback).
- Ввод ограничен 60 000 символов за запрос (можно изменить в `schemas.py` / `main.py`).
