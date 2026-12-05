from fastapi import APIRouter

from app.api.accounts import router as accounts_router
from app.api.agent import router as agent_router
from app.api.analytics import router as analytics_router
from app.api.auth import router as auth_router
from app.api.budgets import router as budgets_router
from app.api.categories import router as categories_router
from app.api.chat import router as chat_router
from app.api.exports import router as exports_router
from app.api.gateway_admin import router as gateway_admin_router
from app.api.insights import router as insights_router
from app.api.lender import router as lender_router
from app.api.loans import router as loans_router
from app.api.onboarding import budget_router as onboarding_budget_router
from app.api.onboarding import router as onboarding_router
from app.api.rag import router as rag_router
from app.api.recurring import router as recurring_router
from app.api.transactions import router as transactions_router
from app.api.users import router as users_router
from app.api.voice import router as voice_router
from app.api.voice_agent import router as voice_agent_router

api_router = APIRouter(prefix="/api/v1")

api_router.include_router(auth_router)
api_router.include_router(users_router)
api_router.include_router(accounts_router)
api_router.include_router(categories_router)
api_router.include_router(transactions_router)
# IMPORTANT: register before budgets_router so its `/budgets/{budget_id}`
# catch-all doesn't shadow `/budgets/overall-progress`.
api_router.include_router(onboarding_budget_router)
api_router.include_router(budgets_router)
api_router.include_router(chat_router)
api_router.include_router(agent_router)
api_router.include_router(voice_router)
api_router.include_router(voice_agent_router)
api_router.include_router(analytics_router)
api_router.include_router(insights_router)
api_router.include_router(exports_router)
api_router.include_router(rag_router)
api_router.include_router(recurring_router)
api_router.include_router(loans_router)
api_router.include_router(lender_router)
api_router.include_router(onboarding_router)
api_router.include_router(gateway_admin_router)
