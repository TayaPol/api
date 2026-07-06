import time
import logging
from typing import List, Optional
from starlette.middleware.base import BaseHTTPMiddleware
from fastapi import Request

logger = logging.getLogger()


class LoggingMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, skip_paths: Optional[List[str]] = None):
        super().__init__(app) # не сможет правильно инициализироваться без этого
        # Список путей, которые не нужно логировать
        self.skip_paths = skip_paths or ["/health", "/metrics", "/docs", "/openapi.json"]

    async def dispatch(self, request: Request, call_next):
        # Пропускаем служебные пути
        if request.url.path in self.skip_paths:
            return await call_next(request)

        # Собираем данные о запросе
        method = request.method
        path = request.url.path
        query = request.url.query
        client_ip = request.client.host if request.client else "unknown" # если клиент существует, то берем его IP-адрес, иначе "неизвестный"
        user_agent = request.headers.get("user-agent", "")

        # Логируем начало запроса
        logger.info(
            f"REQUEST: {method} {path}?{query} | IP: {client_ip} | UA: {user_agent}"
        )

        start_time = time.perf_counter()

        try:
            # Передаём запрос дальше
            response = await call_next(request) # получаем ответ от следующего эндпоинта
            duration = time.perf_counter() - start_time # время обработки запроса

            # Логируем успешный ответ
            logger.info(
                f"RESPONSE: {method} {path} -> {response.status_code} | Duration: {duration:.4f}s"
            )
            return response

        except Exception as e:
            # Логируем ошибку (попадёт и в консоль и в файл)
            duration = time.perf_counter() - start_time
            logger.error(
                f"ERROR: {method} {path} | {e.__class__.__name__}: {e} | Duration: {duration:.4f}s",
                exc_info=True   # последовательность, приводящая к ошибке
            )
            # глобальный обработчик ошибок
            raise