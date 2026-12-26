# -*- coding: utf-8 -*-
"""Портал приёма и ИИ-разбора клиентских заявок (AI Intake Portal).

Локальный сервер на стандартной библиотеке Python 3:
- раздаёт статические файлы из папки web/;
- обрабатывает POST /api/analyze: валидирует ввод и отправляет запрос
  в ProxyAPI (модель DeepSeek), возвращая JSON с разбором обращения.

Настройки читаются из файла .env (не входит в Git).
"""

import json
import os
import re
import urllib.error
import urllib.request
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
WEB_DIR = BASE_DIR / "web"
ENV_FILE = BASE_DIR / ".env"

MAX_TEXT_LENGTH = 1500
REQUEST_TIMEOUT_SECONDS = 60

CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
}


def load_env(path=ENV_FILE):
    """Читает простой .env (KEY=VALUE, строки комментариев через #)."""
    env = {}
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError:
        return env
    for line in raw.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key:
            env[key] = value
    return env


ENV = load_env()

PROXYAPI_KEY = os.environ.get("PROXYAPI_KEY") or ENV.get("PROXYAPI_KEY", "")
PROXYAPI_BASE_URL = (
    os.environ.get("PROXYAPI_BASE_URL")
    or ENV.get("PROXYAPI_BASE_URL")
    or "https://api.proxyapi.ru/v1"
).rstrip("/")
PROXYAPI_MODEL = (
    os.environ.get("PROXYAPI_MODEL")
    or ENV.get("PROXYAPI_MODEL")
    or "deepseek/deepseek-v4.1-flash-1214"
)
PORT = int(os.environ.get("PORT") or ENV.get("PORT") or 8780)

SYSTEM_PROMPT = (
    "Ты — помощник оператора приёма клиентских заявок. "
    "Проанализируй обращение клиента и верни СТРОГО JSON без какого-либо "
    "другого текста, в кодировке UTF-8, со следующими полями:\n"
    '{"category": "<категория обращения>", '
    '"priority": "<Низкий | Средний | Высокий>", '
    '"summary": "<краткая суть в 1-2 предложениях>", '
    '"draft_reply": "<готовый вежливый черновик ответа клиенту на русском>"}\n'
    "Категория — одна короткая тема (например: техническая проблема, счёт и оплата, "
    "доставка, вопрос об услуге, жалоба, другое). "
    "Приоритет выбирай по срочности: Высокий — сбой, риск потери данных, деньги; "
    "Средний — нужна помощь, но не срочно; Низкий — вопрос или пожелание."
)


def validate_payload(payload):
    """Валидация на сервере. Возвращает (errors, contact, text)."""
    errors = []
    contact = str(payload.get("contact", "")).strip()
    text = str(payload.get("text", "")).strip()

    if not contact:
        errors.append("Укажите контакт клиента.")
    if not text:
        errors.append("Введите текст обращения.")
    elif len(text) > MAX_TEXT_LENGTH:
        errors.append(
            f"Текст обращения длиннее {MAX_TEXT_LENGTH} символов "
            f"(получено {len(text)})."
        )
    return errors, contact, text


def extract_json_object(content):
    """Достаёт JSON-объект из ответа модели (допускаются обрамления)."""
    content = content.strip()
    match = re.search(r"```(?:json)?\s*(.*?)```", content, re.DOTALL)
    if match:
        content = match.group(1).strip()
    start = content.find("{")
    end = content.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise ValueError("В ответе модели не найден JSON.")
    return json.loads(content[start : end + 1])


def call_proxyapi(contact, text):
    """Отправляет запрос в ProxyAPI и возвращает разобранные поля."""
    user_prompt = (
        f"Контакт клиента: {contact}\n"
        f"Текст обращения:\n{text}\n\n"
        "Верни строго JSON с полями category, priority, summary, draft_reply."
    )
    body = json.dumps(
        {
            "model": PROXYAPI_MODEL,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0.3,
        }
    ).encode("utf-8")

    request = urllib.request.Request(
        f"{PROXYAPI_BASE_URL}/chat/completions",
        data=body,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {PROXYAPI_KEY}",
        },
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
        data = json.loads(response.read().decode("utf-8"))

    content = data["choices"][0]["message"]["content"]
    parsed = extract_json_object(content)

    priority = str(parsed.get("priority", "")).strip().capitalize()
    if priority not in ("Низкий", "Средний", "Высокий"):
        priority = "Средний"

    return {
        "category": str(parsed.get("category", "")).strip() or "Другое",
        "priority": priority,
        "summary": str(parsed.get("summary", "")).strip(),
        "draft_reply": str(parsed.get("draft_reply", "")).strip(),
    }


class RequestHandler(BaseHTTPRequestHandler):
    server_version = "IntakePortal/1.0"

    def log_message(self, format, *args):  # compact logs without secrets
        print(f"[{self.log_date_time_string()}] {format % args}")

    # ---------- helpers ----------

    def send_json(self, status, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def send_file(self, file_path):
        try:
            content = file_path.read_bytes()
        except OSError:
            self.send_json(HTTPStatus.NOT_FOUND, {"error": "Файл не найден."})
            return
        content_type = CONTENT_TYPES.get(file_path.suffix, "application/octet-stream")
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    # ---------- routes ----------

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path in ("/", "/index.html"):
            self.send_file(WEB_DIR / "index.html")
            return
        if path.startswith("/api/"):
            self.send_json(
                HTTPStatus.NOT_FOUND, {"error": "Метод не поддерживается."}
            )
            return
        self.serve_static(path)

    def serve_static(self, path):
        # Защита от выхода за пределы web/ (path traversal).
        relative = path.lstrip("/") or "index.html"
        candidate = (WEB_DIR / relative).resolve()
        try:
            candidate.relative_to(WEB_DIR.resolve())
        except ValueError:
            self.send_json(HTTPStatus.FORBIDDEN, {"error": "Доступ запрещён."})
            return
        if candidate.is_file():
            self.send_file(candidate)
        else:
            self.send_json(HTTPStatus.NOT_FOUND, {"error": "Файл не найден."})

    def do_POST(self):
        path = self.path.split("?", 1)[0]
        if path != "/api/analyze":
            self.send_json(
                HTTPStatus.NOT_FOUND, {"error": "Маршрут не найден."}
            )
            return

        # Ограничиваем размер тела запроса (1500 символов + контакт + служебные).
        try:
            length = int(self.headers.get("Content-Length", 0))
        except ValueError:
            length = 0
        if length <= 0 or length > 64 * 1024:
            self.send_json(
                HTTPStatus.BAD_REQUEST,
                {"error": "Пустой или слишком большой запрос."},
            )
            return

        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            self.send_json(
                HTTPStatus.BAD_REQUEST, {"error": "Некорректный формат запроса."}
            )
            return

        errors, contact, text = validate_payload(payload)
        if errors:
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": " ".join(errors)})
            return

        if not PROXYAPI_KEY:
            self.send_json(
                HTTPStatus.SERVICE_UNAVAILABLE,
                {
                    "error": (
                        "API-ключ не настроен. Создайте файл .env на основе "
                        ".env.example и укажите PROXYAPI_KEY."
                    )
                },
            )
            return

        try:
            result = call_proxyapi(contact, text)
        except urllib.error.HTTPError as exc:
            self.send_json(
                HTTPStatus.BAD_GATEWAY,
                {"error": f"API вернул ошибку (HTTP {exc.code}). Попробуйте позже."},
            )
            return
        except (urllib.error.URLError, TimeoutError, OSError):
            self.send_json(
                HTTPStatus.BAD_GATEWAY,
                {"error": "Сервис ИИ недоступен. Проверьте соединение и повторите."},
            )
            return
        except (ValueError, KeyError, IndexError):
            self.send_json(
                HTTPStatus.BAD_GATEWAY,
                {"error": "Не удалось разобрать ответ ИИ. Попробуйте ещё раз."},
            )
            return

        self.send_json(HTTPStatus.OK, result)


def main():
    server = ThreadingHTTPServer(("0.0.0.0", PORT), RequestHandler)
    print(f"Портал приёма заявок запущен: http://localhost:{PORT}")
    print("Остановка: Ctrl+C")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
