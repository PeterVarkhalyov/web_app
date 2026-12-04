"""Реализует HTTP-сервер, маршрутизацию страниц и обработку формы."""

from __future__ import annotations

from enum import Enum
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import cast
from urllib.parse import parse_qs, urlparse

HOST = "127.0.0.1"
PORT = 8000
BASE_DIR = Path(__file__).resolve().parent.parent
TEMPLATES_DIR = BASE_DIR / "templates"
CSS_DIR = BASE_DIR / "css"


class ServerMode(str, Enum):
    """Доступные режимы работы сервера."""

    CONTACTS_ONLY = "GET всегда возвращает Контакты"
    NORMAL = "Обычная маршрутизация"


NORMAL_ROUTES = {
    "/": "index.html",
    "/index": "index.html",
    "/index.html": "index.html",
    "/catalog": "catalog.html",
    "/catalog.html": "catalog.html",
    "/category": "category.html",
    "/category.html": "category.html",
    "/contacts": "contacts.html",
    "/contacts.html": "contacts.html",
}


class WebAppHTTPServer(ThreadingHTTPServer):
    """HTTP-сервер с выбранным режимом маршрутизации."""

    def __init__(
        self,
        server_address: tuple[str, int],
        handler_class: type[BaseHTTPRequestHandler],
        mode: ServerMode,
    ) -> None:
        """Инициализирует сервер и сохраняет выбранный режим маршрутизации."""

        self.mode = mode
        super().__init__(server_address, handler_class)


class WebAppHandler(BaseHTTPRequestHandler):
    """HTTP-обработчик страниц и формы учебного приложения."""

    @staticmethod
    def _read_file(file_path: Path) -> bytes:
        """Читает файл в двоичном режиме и возвращает его содержимое."""

        with open(file_path, "rb") as file:
            return file.read()

    @property
    def server_mode(self) -> ServerMode:
        """Возвращает режим маршрутизации текущего HTTP-сервера."""

        return cast(WebAppHTTPServer, self.server).mode

    def _send_response(self, content: bytes, content_type: str, status: int = 200) -> None:
        """Отправляет клиенту HTTP-ответ с содержимым и заголовками."""

        self.send_response(status)
        self.send_header("Content-type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def _send_internal_error(self, error: OSError) -> None:
        """Отправляет шаблон ошибки 500 или резервный HTML-текст."""

        try:
            content = self._read_file(TEMPLATES_DIR / "500.html")
        except OSError:
            content = f"<h1>500</h1><p>Ошибка чтения файла: {error}</p>".encode("utf-8")
        self._send_response(content, "text/html; charset=utf-8", status=500)

    def _send_template(self, template_name: str, status: int = 200) -> None:
        """Читает HTML-шаблон и отправляет его с указанным статусом."""

        try:
            content = self._read_file(TEMPLATES_DIR / template_name)
        except OSError as error:
            self._send_internal_error(error)
            return
        self._send_response(content, "text/html; charset=utf-8", status=status)

    def _send_styles(self) -> None:
        """Читает и отправляет пользовательскую таблицу стилей."""

        try:
            content = self._read_file(CSS_DIR / "styles.css")
        except OSError as error:
            self._send_internal_error(error)
            return
        self._send_response(content, "text/css; charset=utf-8")

    def do_GET(self) -> None:
        """Возвращает страницу согласно выбранному режиму сервера."""

        path = urlparse(self.path).path
        if path == "/css/styles.css":
            self._send_styles()
            return

        if self.server_mode is ServerMode.CONTACTS_ONLY:
            self._send_template("contacts.html")
            return

        template_name = NORMAL_ROUTES.get(path)
        if template_name is None:
            self._send_template("404.html", status=404)
            return

        self._send_template(template_name)

    def do_POST(self) -> None:
        """Печатает принятые POST-данные и возвращает страницу контактов."""

        try:
            content_length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._send_template("500.html", status=400)
            return

        raw_data = self.rfile.read(content_length)
        charset = self.headers.get_content_charset() or "utf-8"
        decoded_data = raw_data.decode(charset, errors="replace")

        print("\n--- Принят POST-запрос ---")
        print(f"Путь: {self.path}")
        print(f"Клиент: {self.client_address[0]}:{self.client_address[1]}")
        print("Заголовки:")
        for header, value in self.headers.items():
            print(f"  {header}: {value}")
        print(f"Тело запроса: {decoded_data}")

        if self.headers.get_content_type() == "application/x-www-form-urlencoded":
            print("Поля формы:")
            for field, values in parse_qs(decoded_data, keep_blank_values=True).items():
                for value in values:
                    print(f"  {field}: {value}")
        print("--- Конец POST-запроса ---\n")

        self._send_template("contacts.html")


def choose_server_mode() -> ServerMode:
    """Показывает меню и возвращает выбранный пользователем режим."""

    while True:
        print("\nВыберите режим сервера:")
        print("1. GET-запрос всегда возвращает страницу «Контакты»")
        print("2. Нормальный режим")
        choice = input("Введите 1 или 2: ").strip()

        if choice == "1":
            return ServerMode.CONTACTS_ONLY
        if choice == "2":
            return ServerMode.NORMAL

        print("Некорректный выбор. Введите 1 или 2.")


def run_server(
    host: str = HOST,
    port: int = PORT,
    mode: ServerMode | None = None,
) -> None:
    """Запускает сервер и корректно закрывает его после остановки."""

    selected_mode = mode if mode is not None else choose_server_mode()
    server = WebAppHTTPServer((host, port), WebAppHandler, selected_mode)
    print(f"Сервер запущен: http://{host}:{port}")
    print(f"Режим: {selected_mode.value}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nСервер остановлен")
    finally:
        server.server_close()
