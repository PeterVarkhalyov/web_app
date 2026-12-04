"""Проверяет режимы работы, маршрутизацию и обработку запросов сервера."""

from __future__ import annotations

import builtins
import io
import threading
import unittest
from contextlib import redirect_stdout
from http.client import HTTPConnection, HTTPResponse
from pathlib import Path
from typing import Any, ClassVar
from unittest.mock import MagicMock, patch
from urllib.parse import urlencode

from src.server import (
    TEMPLATES_DIR,
    ServerMode,
    WebAppHandler,
    WebAppHTTPServer,
    choose_server_mode,
    run_server,
)


class WebAppHandlerTestCase(unittest.TestCase):
    """Интеграционные тесты HTTP-обработчика в двух режимах сервера."""

    contacts_server: ClassVar[WebAppHTTPServer]
    normal_server: ClassVar[WebAppHTTPServer]
    threads: ClassVar[list[threading.Thread]]
    contacts_port: ClassVar[int]
    normal_port: ClassVar[int]

    @classmethod
    def setUpClass(cls) -> None:
        """Запускает два тестовых сервера на свободных локальных портах."""

        cls.contacts_server = WebAppHTTPServer(
            ("127.0.0.1", 0),
            WebAppHandler,
            ServerMode.CONTACTS_ONLY,
        )
        cls.normal_server = WebAppHTTPServer(
            ("127.0.0.1", 0),
            WebAppHandler,
            ServerMode.NORMAL,
        )
        cls.threads = [
            threading.Thread(
                target=cls.contacts_server.serve_forever,
                daemon=True,
            ),
            threading.Thread(
                target=cls.normal_server.serve_forever,
                daemon=True,
            ),
        ]
        for thread in cls.threads:
            thread.start()
        cls.contacts_port = cls.contacts_server.server_address[1]
        cls.normal_port = cls.normal_server.server_address[1]

    @classmethod
    def tearDownClass(cls) -> None:
        """Останавливает тестовые серверы и ожидает завершения потоков."""

        for server in (cls.contacts_server, cls.normal_server):
            server.shutdown()
            server.server_close()
        for thread in cls.threads:
            thread.join(timeout=2)

    def request(
        self,
        method: str,
        path: str,
        *,
        normal_mode: bool = False,
        body: bytes | None = None,
        headers: dict[str, str] | None = None,
    ) -> tuple[HTTPResponse, bytes]:
        """Выполняет HTTP-запрос к серверу в выбранном тестовом режиме."""

        port = self.normal_port if normal_mode else self.contacts_port
        connection = HTTPConnection("127.0.0.1", port, timeout=2)
        connection.request(method, path, body=body, headers=headers or {})
        response = connection.getresponse()
        content = response.read()
        connection.close()
        return response, content

    def test_contacts_only_mode_returns_contacts_for_every_page(self) -> None:
        """Проверяет возврат контактов для всех адресов в учебном режиме."""

        paths = [
            "/",
            "/catalog",
            "/category",
            "/contacts",
            "/orders.html",
            "/unknown?value=1",
        ]
        for path in paths:
            with self.subTest(path=path):
                response, content = self.request("GET", path)
                self.assertEqual(response.status, 200)
                self.assertIn("Контакты", content.decode("utf-8"))
                self.assertTrue(response.getheader("Content-type", "").startswith("text/html"))

    def test_normal_mode_returns_configured_pages(self) -> None:
        """Проверяет доступность зарегистрированных маршрутов обычного режима."""

        expected_pages = {
            "/": "Главная",
            "/index": "Главная",
            "/index.html": "Главная",
            "/catalog": "Каталог",
            "/catalog.html": "Каталог",
            "/category": "Категория 1",
            "/category.html": "Категория 1",
            "/contacts": "Контакты",
            "/contacts.html": "Контакты",
        }
        for path, heading in expected_pages.items():
            with self.subTest(path=path):
                response, content = self.request("GET", path, normal_mode=True)
                self.assertEqual(response.status, 200)
                self.assertIn(heading, content.decode("utf-8"))

    def test_orders_and_unknown_page_return_404_in_normal_mode(self) -> None:
        """Проверяет ошибку 404 для заказов и неизвестного адреса."""

        for path in ("/orders.html", "/unknown"):
            with self.subTest(path=path):
                response, content = self.request("GET", path, normal_mode=True)
                self.assertEqual(response.status, 404)
                self.assertIn("Страница не найдена", content.decode("utf-8"))

    def test_styles_route(self) -> None:
        """Проверяет возврат CSS-файла с правильным типом содержимого."""

        response, content = self.request("GET", "/css/styles.css", normal_mode=True)
        self.assertEqual(response.status, 200)
        self.assertIn(b"--sidebar-width", content)
        self.assertTrue(response.getheader("Content-type", "").startswith("text/css"))

    def test_all_templates_have_required_page_structure(self) -> None:
        """Проверяет header, body, main, footer и Bootstrap во всех шаблонах."""

        for template_path in TEMPLATES_DIR.glob("*.html"):
            with self.subTest(template=template_path.name):
                html = template_path.read_text(encoding="utf-8")
                for tag in ("header", "body", "main", "footer"):
                    self.assertIn(f"<{tag}", html)
                    self.assertIn(f"</{tag}>", html)
                self.assertIn("bootstrap@5.3.3", html)

    def test_template_read_error_returns_500_page(self) -> None:
        """Проверяет страницу 500 при ошибке чтения HTML-шаблона."""

        original_open = builtins.open

        def selective_open(file: str | Path, *args: Any, **kwargs: Any) -> Any:
            """Имитирует ошибку только при чтении страницы контактов."""

            if Path(file).name == "contacts.html":
                raise OSError("test read error")
            return original_open(file, *args, **kwargs)

        with patch("builtins.open", side_effect=selective_open):
            response, content = self.request("GET", "/contacts")

        self.assertEqual(response.status, 500)
        self.assertIn("Внутренняя ошибка сервера", content.decode("utf-8"))

    def test_styles_read_error_returns_500_page(self) -> None:
        """Проверяет страницу 500 при ошибке чтения таблицы стилей."""

        original_open = builtins.open

        def selective_open(file: str | Path, *args: Any, **kwargs: Any) -> Any:
            """Имитирует ошибку только при чтении CSS-файла."""

            if Path(file).name == "styles.css":
                raise OSError("test CSS read error")
            return original_open(file, *args, **kwargs)

        with patch("builtins.open", side_effect=selective_open):
            response, content = self.request("GET", "/css/styles.css")

        self.assertEqual(response.status, 500)
        self.assertIn("Внутренняя ошибка сервера", content.decode("utf-8"))

    def test_500_template_read_error_uses_fallback_html(self) -> None:
        """Проверяет резервный HTML при недоступности всех файлов."""

        with patch("builtins.open", side_effect=OSError("all files unavailable")):
            response, content = self.request("GET", "/contacts")

        self.assertEqual(response.status, 500)
        self.assertIn("<h1>500</h1>", content.decode("utf-8"))
        self.assertIn("all files unavailable", content.decode("utf-8"))

    def test_post_prints_all_form_fields(self) -> None:
        """Проверяет печать всех полей HTML-формы в консоль."""

        body = urlencode(
            {
                "name": "Иван",
                "email": "ivan@example.com",
                "message": "Привет",
            }
        ).encode()
        headers = {
            "Content-Type": "application/x-www-form-urlencoded",
            "Content-Length": str(len(body)),
        }
        output = io.StringIO()

        with redirect_stdout(output):
            response, content = self.request(
                "POST",
                "/contacts",
                body=body,
                headers=headers,
            )

        console = output.getvalue()
        self.assertEqual(response.status, 200)
        self.assertIn("Контакты", content.decode("utf-8"))
        self.assertIn("name: Иван", console)
        self.assertIn("email: ivan@example.com", console)
        self.assertIn("message: Привет", console)

    def test_post_prints_non_form_body_with_declared_charset(self) -> None:
        """Проверяет печать тела POST-запроса, не являющегося формой."""

        body = '{"message": "Привет"}'.encode("utf-8")
        headers = {
            "Content-Type": "application/json; charset=utf-8",
            "Content-Length": str(len(body)),
        }
        output = io.StringIO()

        with redirect_stdout(output):
            response, _ = self.request(
                "POST",
                "/api",
                normal_mode=True,
                body=body,
                headers=headers,
            )

        self.assertEqual(response.status, 200)
        self.assertIn('{"message": "Привет"}', output.getvalue())
        self.assertNotIn("Поля формы:", output.getvalue())

    def test_invalid_content_length_returns_400(self) -> None:
        """Проверяет статус 400 при некорректном Content-Length."""

        response, content = self.request(
            "POST",
            "/contacts",
            headers={"Content-Length": "invalid"},
        )
        self.assertEqual(response.status, 400)
        self.assertIn("Внутренняя ошибка сервера", content.decode("utf-8"))


class ServerStartupTestCase(unittest.TestCase):
    """Модульные тесты меню выбора режима и запуска сервера."""

    def test_mode_menu_repeats_until_contacts_mode_is_selected(self) -> None:
        """Проверяет повтор меню и выбор режима страницы контактов."""

        output = io.StringIO()
        with patch("builtins.input", side_effect=["invalid", "1"]):
            with redirect_stdout(output):
                mode = choose_server_mode()

        self.assertIs(mode, ServerMode.CONTACTS_ONLY)
        self.assertIn("Некорректный выбор", output.getvalue())

    def test_mode_menu_selects_normal_mode(self) -> None:
        """Проверяет выбор обычного режима сервера."""

        with patch("builtins.input", return_value="2"):
            with redirect_stdout(io.StringIO()):
                mode = choose_server_mode()

        self.assertIs(mode, ServerMode.NORMAL)

    @patch("src.server.WebAppHTTPServer")
    def test_run_server_with_explicit_mode(self, server_class: MagicMock) -> None:
        """Проверяет запуск сервера с режимом, переданным явно."""

        server = server_class.return_value
        with redirect_stdout(io.StringIO()):
            run_server("127.0.0.1", 9000, ServerMode.NORMAL)

        server_class.assert_called_once_with(
            ("127.0.0.1", 9000),
            WebAppHandler,
            ServerMode.NORMAL,
        )
        server.serve_forever.assert_called_once_with()
        server.server_close.assert_called_once_with()

    @patch("src.server.WebAppHTTPServer")
    @patch("src.server.choose_server_mode", return_value=ServerMode.CONTACTS_ONLY)
    def test_run_server_uses_menu_and_handles_keyboard_interrupt(
        self,
        choose_mode: MagicMock,
        server_class: MagicMock,
    ) -> None:
        """Проверяет выбор режима через меню и остановку с клавиатуры."""

        server = server_class.return_value
        server.serve_forever.side_effect = KeyboardInterrupt
        output = io.StringIO()

        with redirect_stdout(output):
            run_server()

        choose_mode.assert_called_once_with()
        self.assertIn("Сервер остановлен", output.getvalue())
        server.server_close.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
