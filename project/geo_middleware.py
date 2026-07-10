import logging
from pathlib import Path
from typing import List, Optional
from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware
import geoip2.database
from geoip2.errors import AddressNotFoundError
from project.log_config import logger

# путь к файлу
DB_PATH = "project/geoip/GeoLite2-Country.mmdb"

try:
    geoip_reader = geoip2.database.Reader(DB_PATH) # загружаем бд
    logger.info(f"GeoIP база загружена из {DB_PATH}")
except Exception as e:
    logger.error(f"Ошибка GeoIP: {e}")
    geoip_reader = None


def get_country_code(ip_address: str) -> str | None:
    if not geoip_reader:
        return None
    # пропускаем локальные адреса, тк программа не найдет их в базе
    if ip_address in ("127.0.0.1", "::1", "localhost"):
        return None
    try:
        response = geoip_reader.country(ip_address) # получаем данные о стране для данного IP
        return response.country.iso_code # показывает код стран из БД
    except AddressNotFoundError:
        logger.debug(f"IP {ip_address} не найден в базе")
        return None
    except Exception as e:
        logger.error(f"Ошибка определения страны для IP {ip_address}: {e}")
        return None


class CountryBlockMiddleware(BaseHTTPMiddleware):
    def __init__(
        self,
        app, # само приложение
        allowed_countries: Optional[List[str]] = None, # список разрешенных стран
        block_message: str = "Для лучшей работы отключите VPN",
        skip_paths: Optional[List[str]] = None, # список на что не распространяется мидллваре
    ):
        super().__init__(app)
        self.allowed_countries = allowed_countries or ["RU"]
        self.block_message = block_message
        self.skip_paths = skip_paths or ["/health", "/metrics", "/docs", "/openapi.json"]

    def get_client_ip(self, request: Request) -> str:
        cf_ip = request.headers.get("CF-Connecting-IP") # там лежит ip пользователя
        if cf_ip:
            return cf_ip
        forwarded = request.headers.get("X-Forwarded-For") # там лежит ip пользователя
        if forwarded:
            # Берём самый левый IP (исходный клиент)
            return forwarded.split(",")[0].strip()
        # Если прокси нет – берём IP из соединения
        return request.client.host if request.client else "unknown"

    async def dispatch(self, request: Request, call_next):
        # Пропускаем служебные пути
        if request.url.path in self.skip_paths:
            return await call_next(request)

        # Получаем реальный IP клиента
        client_ip = self.get_client_ip(request)

        # Определяем страну
        country_code = get_country_code(client_ip)

        # Если страна не None и не в списке разрешённых – блокируем
        if country_code and country_code not in self.allowed_countries:
            logger.warning(
                f"Блокировка запроса: IP {client_ip}, страна {country_code or 'неизвестна'}, "
                f"метод {request.method} {request.url.path}"
            )
            return JSONResponse(
                status_code=403,
                content={"detail": self.block_message},
            )

        # Если всё хорошо передаём запрос дальше
        return await call_next(request)