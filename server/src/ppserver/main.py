from fastapi import FastAPI, HTTPException
from fastapi import Depends
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession
from ppserver.dependencies import get_current_admin
from ppserver.models import Admin, Organisation
from ppserver.schemas import AdminResponse
from ppserver.database import get_db
from ppserver.routers import enrollment
from ppserver.routers import app_categories
from pathlib import Path
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from ppserver.routers import reports
from ppserver.routers import devices
from ppserver.routers import employees
from ppserver.routers import auth as auth_router
from ppserver.routers import screenshots

app = FastAPI(title="Mycelium API")

# CORS for local frontend dev servers (Vite / Live Server)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:5500",
        "http://127.0.0.1:5500",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(devices.router)
app.include_router(enrollment.router)
app.include_router(reports.router)
app.include_router(auth_router.router)
app.include_router(employees.router)
app.include_router(app_categories.router)
app.include_router(screenshots.device_router)
app.include_router(screenshots.admin_router)

@app.get("/")
def home():
    dashboard_index = DASHBOARD_DIR / "index.html"
    if dashboard_index.is_file():
        return FileResponse(dashboard_index)
    return {"message": "Mycelium API is running"}

@app.get("/health/db")
async def check_database(db: AsyncSession = Depends(get_db)):
    result = await db.execute(text("SELECT current_database()"))

    return {
        "status": "connected",
        "database": result.scalar_one()
    }

@app.get("/auth/me", response_model=AdminResponse)
async def get_me(
    admin: Admin = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
):
    organisation_name = await db.scalar(
        select(Organisation.name).where(Organisation.org_id == admin.org_id)
    )
    return AdminResponse(
        admin_id=admin.admin_id, label=admin.label, org_id=admin.org_id,
        organisation_name=organisation_name, created_at=admin.created_at,
        last_seen=admin.last_seen,
    )

# Serve chart colors directly so dashboard edits take effect on refresh.
FRONTEND_DIR = Path(__file__).resolve().parents[3] / "frontend"
DASHBOARD_DIR = FRONTEND_DIR / "dist"

@app.get("/chart-colors.css", include_in_schema=False)
def chart_colors():
    palette = FRONTEND_DIR / "chart-colors.css"
    if not palette.is_file():
        palette = DASHBOARD_DIR / "chart-colors.css"
    if not palette.is_file():
        raise HTTPException(status_code=404)
    return FileResponse(palette, media_type="text/css", headers={"Cache-Control": "no-store"})

# Serve built frontend in production
if DASHBOARD_DIR.exists():
    app.mount(
        "/",
        StaticFiles(directory=DASHBOARD_DIR, html=True),
        name="dashboard"
    )
