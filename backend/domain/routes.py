"""Mount roster, seating and room inspection APIs."""
from fastapi import APIRouter

from domain import banquet_routes, corridor_routes
from domain.tracing.routes import router as tracing_router

router = APIRouter()
router.include_router(banquet_routes.router)
router.include_router(corridor_routes.router)
router.include_router(tracing_router)
