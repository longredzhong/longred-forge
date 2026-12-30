from litestar import Litestar, get


@get("/")
async def index() -> dict[str, str]:
    return {"service": "litestar-backend-demo", "status": "ok"}


@get("/health")
async def health() -> dict[str, str]:
    return {"status": "healthy"}


app = Litestar(route_handlers=[index, health])
