from fastapi import FastAPI
from fastapi.responses import RedirectResponse

from app.db import banco_no_ar
from app.rotas import agente, tickets

app = FastAPI(title="Assistente de suporte com IA")
app.include_router(tickets.router)
app.include_router(agente.router)


@app.get("/", include_in_schema=False)
def raiz() -> RedirectResponse:
    return RedirectResponse("/docs")


@app.get("/health")
def health() -> dict[str, bool]:
    return {"api": True, "banco": banco_no_ar()}
