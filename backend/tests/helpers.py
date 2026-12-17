from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import httpx2


def make_completion(content: str, finish_reason: str | None = "stop") -> Any:
    return SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(content=content),
                finish_reason=finish_reason,
            )
        ]
    )


class FakeCompletions:
    def __init__(self, responses: list[Any]) -> None:
        self._responses = list(responses)
        self.calls: list[dict[str, Any]] = []

    def create(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        if not self._responses:
            raise AssertionError("FakeCompletions received more calls than expected")
        outcome = self._responses.pop(0)
        if callable(outcome):
            outcome = outcome(kwargs)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome


class FakeClient:
    def __init__(self, responses: list[Any]) -> None:
        self.completions = FakeCompletions(responses)
        self.chat = SimpleNamespace(completions=self.completions)
        self.closed = False

    def close(self) -> None:
        self.closed = True


def ai_payload(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "title": "Pilot launch",
        "date": "2026-05-14",
        "duration": "45 minutes",
        "participants": ["Anna (Product)", "Ilya (Engineering)", "Maria (Design)"],
        "summary": [
            "MVP backend is almost ready.",
            "Design is finalized except profile contrast.",
            "Pilot launches on May 25 for 50 users.",
        ],
        "topics": [
            {"title": "MVP readiness", "notes": "Only payments integration is left."},
            {"title": "Design", "notes": "Contrast on the profile screen needs a fix."},
        ],
        "decisions": ["Launch the pilot on May 25 with 50 users."],
        "action_items": [
            {"owner": "Ilya", "task": "Connect payments", "due_date": "May 20", "status": "In progress"},
            {"owner": "Maria", "task": "Fix profile contrast", "due_date": "May 16", "status": "Open"},
        ],
        "risks_open_questions": ["Payments delay may shift the launch."],
    }
    payload.update(overrides)
    return payload


def ai_json(**overrides: Any) -> str:
    return json.dumps(ai_payload(**overrides), ensure_ascii=False)


def sample_meeting(**overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "language": "ru",
        "title": "Запуск пилота мобильного приложения",
        "date": "2026-05-14",
        "duration": "45 минут",
        "participants": ["Анна (продукт)", "Илья (разработка)", "Мария (дизайн)"],
        "summary": ["Бэкенд почти готов", "Пилот запускаем 25 мая на 50 пользователях"],
        "topics": [
            {"title": "Готовность MVP", "notes": "Осталось подключить оплату. Дизайн финализирован."},
        ],
        "decisions": ["Запустить пилот 25 мая"],
        "action_items": [
            {"owner": "Илья", "task": "Подключить оплату", "due_date": "20 мая", "status": "In progress"},
            {"owner": "Мария", "task": "Поправить контраст", "due_date": "16 мая", "status": "Done"},
        ],
        "risks_open_questions": ["Задержка интеграции оплаты может сдвинуть запуск"],
    }
    data.update(overrides)
    return data


def http_request() -> httpx2.Request:
    return httpx2.Request("POST", "https://ai.example.invalid/v1/chat/completions")


def http_response(status_code: int) -> httpx2.Response:
    return httpx2.Response(status_code, request=http_request(), json={"error": {"message": "stub"}})
