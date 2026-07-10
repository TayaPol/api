import os
from dotenv import load_dotenv
import time
from datetime import datetime, timedelta, timezone
from collections import defaultdict
from typing import Optional, List
from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware
from project.dbforapi import Session, BlockedIP
from project.log_config import logger


load_dotenv()

RATE_LIMIT = int(os.getenv("RATE_LIMIT")) # максимальное число запросов за период
TIME_WINDOW = int(os.getenv("TIME_WINDOW")) # период в секундах
BLOCK_DURATION = int(os.getenv("BLOCK_DURATION")) # время блокировки в секундах


request_history = defaultdict(list) # это виртуальный словрь, где будут хранится все ip с который был сделан запрос в приложение


class RateLimitMiddleware(BaseHTTPMiddleware):
    def __init__(
        self,
        app, # приложение
        rate_limit: Optional[int] = None, # список максимального количества запросов
        time_window: Optional[int] = None, # период времени для запросов
        block_duration: Optional[int] = None, # на сколько заблокировали
        skip_paths: Optional[List[str]] = None, # пути, на которые  не распространяется мидллваре
    ):
        super().__init__(app)
        self.rate_limit = rate_limit or RATE_LIMIT
        self.time_window = time_window or TIME_WINDOW
        self.block_duration = block_duration or BLOCK_DURATION
        self.skip_paths = skip_paths or ["/health", "/metrics", "/docs", "/openapi.json"]

    def get_client_ip(self, request: Request) -> str:
        # берем через прокси ip пользователя (нет - берем просто с request.client.host)
        cf_ip = request.headers.get("CF-Connecting-IP")
        if cf_ip:
            return cf_ip
        forwarded = request.headers.get("X-Forwarded-For")
        if forwarded:
            return forwarded.split(",")[0].strip()
        return request.client.host if request.client else "unknown"

    async def dispatch(self, request: Request, call_next):
        # Пропускаем служебные пути
        if request.url.path in self.skip_paths:
            return await call_next(request)
        # присвоили ip пользователя
        client_ip = self.get_client_ip(request)

        # проверка блокировки в БД
        with Session() as db:   # используем контекстный менеджер для автоматического закрытия
            # проверили не в блоке ли пользователь после того как он сделал запрос
            blocked_entry = db.query(BlockedIP).filter(BlockedIP.ip == client_ip).first()
            # если blocked_entry не None и время блокировки не закончилось , но если blocked_entry None, то проверки не будет
            if blocked_entry and blocked_entry.block_finish > datetime.now(timezone.utc):
                logger.warning(f"Заблокирован IP {client_ip} до {blocked_entry.block_finish}")
                return JSONResponse(
                    status_code=429,
                    content={"detail": "Слишком много запросов. Попробуйте позже."}
                )

        now = time.time() # получает текущее время
        timestamps = request_history[client_ip] # timestamps хранит список времени для ip
        new_timestamps = []  # список для хранения актуального времени
        for t in timestamps:  # проходим по всем старым меткам
            if now - t < self.time_window:  # если метка ещё актуальна (не старше окна)
                new_timestamps.append(t)  # добавляем её в новый список
        timestamps = new_timestamps  # заменяем старый список новым
        timestamps.append(now) # добавляем текущее время в список
        request_history[client_ip] = timestamps # присваиваем словарю с ключом client_ip спсиок времени запросов

        # проверка лимита
        if len(timestamps) > self.rate_limit:
            # вычисляем время окончания блокировки
            block_until = datetime.now(timezone.utc) + timedelta(seconds=self.block_duration)

            # сохраняем блокировку в БД
            with Session() as db:
                existing = db.query(BlockedIP).filter(BlockedIP.ip == client_ip).first()
                if existing:
                    existing.block_finish = block_until
                else:
                    # иначе создаем новую строку
                    new_block = BlockedIP(
                        ip=client_ip,
                        block_start=datetime.now(timezone.utc),
                        block_finish=block_until
                    )
                    db.add(new_block)
                db.commit()

            # Очищаем историю для этого IP
            request_history[client_ip] = []

            logger.warning(f"IP {client_ip} заблокирован до {block_until} из-за частых запросов")

            return JSONResponse(
                status_code=429,
                content={"detail": f"Слишком много запросов. Попробуйте через {self.block_duration // 60} минут."}
            )

        # Пропускаем запрос
        return await call_next(request)