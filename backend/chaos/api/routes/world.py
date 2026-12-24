"""World state, simulation controls, settings and administrator sessions."""

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import distinct, func, select

from ...config import get_settings
from ...models import (
    AuditLog,
    Company,
    CompanyRegion,
    Customer,
    Employee,
    Property,
    Region,
    SimulationTick,
    World,
    utcnow,
)
from .. import control, security
from ..deps import Before, Db, Limit, LiveWorld, last_closed_day
from ..schemas import (
    AiSettings,
    AuditOut,
    LoginIn,
    RegionOut,
    ResetIn,
    SessionOut,
    SettingsOut,
    SettingsPatch,
    SpeedIn,
    StepIn,
    TickOut,
    WorldOut,
    WorldSettings,
    WorldStatus,
)

router = APIRouter()
admin = APIRouter(dependencies=[Depends(security.require_admin)])
HEARTBEAT_LIMIT = timedelta(seconds=30)


def _status(session: Db, world: World) -> WorldStatus:
    beat = world.worker_heartbeat
    return WorldStatus(
        id=world.id, name=world.name, status=world.status, current_tick=world.current_tick, day=world.day,
        hour=world.hour, speed=world.speed, next_tick_at=world.next_tick_at, step_requests=world.step_requests,
        last_error=world.last_error, worker_heartbeat=beat,
        worker_alive=beat is not None and utcnow() - beat < HEARTBEAT_LIMIT,
        last_closed_day=last_closed_day(session, world.id),
    )


def _population(session: Db, world: World) -> int:
    return session.scalar(select(func.count()).where(Customer.world_id == world.id)) or 0


@router.get("/world", tags=["world"])
def get_world_overview(session: Db, world: LiveWorld) -> WorldOut:
    ticks = session.scalars(
        select(SimulationTick).where(SimulationTick.world_id == world.id).order_by(SimulationTick.tick.desc()).limit(24)
    )
    return WorldOut(
        status=_status(session, world), seed=world.seed, population=_population(session, world),
        money_supply=world.money_supply, created_at=world.created_at,
        recent_ticks=[TickOut.model_validate(t) for t in ticks],
    )


@router.get("/world/status", tags=["world"])
def get_status(session: Db, world: LiveWorld) -> WorldStatus:
    return _status(session, world)


@router.get("/world/regions", tags=["world"])
def get_regions(session: Db, world: LiveWorld) -> list[RegionOut]:
    def counts(query):  # type: ignore[no-untyped-def]
        return {row[0]: row[1:] for row in session.execute(query)}

    people = counts(
        select(Customer.region_id, func.count()).where(Customer.world_id == world.id).group_by(Customer.region_id)
    )
    workers = counts(
        select(Employee.region_id, func.count(), func.count().filter(Employee.status == "unemployed"))
        .where(Employee.world_id == world.id).group_by(Employee.region_id)
    )
    companies = counts(
        select(CompanyRegion.region_id, func.count(distinct(CompanyRegion.company_id)))
        .join(Company, Company.id == CompanyRegion.company_id)
        .where(Company.world_id == world.id, Company.status.in_(("active", "distressed")))
        .group_by(CompanyRegion.region_id)
    )
    properties = counts(
        select(Property.region_id, func.count(), func.count(Property.tenant_company_id))
        .where(Property.world_id == world.id).group_by(Property.region_id)
    )
    result = []
    for r in session.scalars(select(Region).where(Region.world_id == world.id).order_by(Region.id)):
        labour, jobless = workers.get(r.id, (0, 0))
        total, leased = properties.get(r.id, (0, 0))
        result.append(
            RegionOut(
                id=r.id, key=r.key, name=r.name, city=r.city, description=r.description,
                population=people.get(r.id, (0,))[0], population_share=r.population_share,
                income_index=r.income_index, rent_index=r.rent_index,
                unemployment=jobless / labour if labour else None, companies=companies.get(r.id, (0,))[0],
                properties=total, properties_leased=leased,
            )
        )
    return result


@router.get("/world/settings", tags=["world"])
def get_settings_view(session: Db, world: LiveWorld) -> SettingsOut:
    s = get_settings()
    return SettingsOut(
        world=WorldSettings(
            seed=world.seed, population=_population(session, world), speed=world.speed,
            sales_tax_rate=world.sales_tax_rate, corporate_tax_rate=world.corporate_tax_rate,
            base_interest_rate=world.base_interest_rate,
        ),
        ai=AiSettings(
            provider=s.ai_provider,
            api_key_configured=bool(s.anthropic_api_key and s.anthropic_api_key.get_secret_value()),
            ceo_model=s.ceo_model, news_model=s.news_model, ceo_effort=s.ceo_effort, news_effort=s.news_effort,
            ceo_think_every_days=s.ceo_think_every_days, ai_fallback=s.ai_fallback,
            ai_news=s.ai_news, max_output_tokens=s.ai_max_output_tokens, timeout_seconds=s.ai_timeout_seconds,
            max_attempts=s.ai_max_attempts, concurrency=s.ai_concurrency,
            daily_token_budget=s.ai_daily_token_budget, total_cost_budget_usd=s.ai_total_cost_budget_usd,
        ),
        log_level=s.log_level, rate_limit_per_minute=s.rate_limit_per_minute,
        admin_rate_limit_per_minute=s.admin_rate_limit_per_minute, admin_enabled=security.admin_enabled(),
    )


@admin.patch("/world/settings", tags=["world"], status_code=204)
def patch_settings(body: SettingsPatch) -> None:
    control.update_settings(body)


@admin.post("/world/reset", tags=["world"], status_code=204)
def reset_world(body: ResetIn) -> None:
    """Archives the current world and creates a new, paused one."""
    control.reset(body)


@admin.post("/simulation/start", tags=["simulation"], status_code=204)
def start() -> None:
    control.run()


@admin.post("/simulation/resume", tags=["simulation"], status_code=204)
def resume() -> None:
    """Same as start. Also clears a halt, after which the worker retries the failed tick."""
    control.run()


@admin.post("/simulation/pause", tags=["simulation"], status_code=204)
def pause() -> None:
    control.pause()


@admin.post("/simulation/speed", tags=["simulation"], status_code=204)
def speed(body: SpeedIn) -> None:
    control.set_speed(body.speed)


@admin.post("/simulation/step", tags=["simulation"], status_code=204)
def step(body: StepIn) -> None:
    """Queues virtual hours for the worker to run while the clock stays paused."""
    control.step(body.hours)


@admin.get("/audit", tags=["simulation"])
def audit(session: Db, world: LiveWorld, limit: Limit = 50, before: Before = None) -> list[AuditOut]:
    query = select(AuditLog).where(AuditLog.world_id == world.id).order_by(AuditLog.id.desc()).limit(limit)
    if before:
        query = query.where(AuditLog.id < before)
    return [AuditOut.model_validate(row) for row in session.scalars(query)]


@router.get("/auth/session", tags=["auth"])
def session_state(request: Request) -> SessionOut:
    enabled = security.admin_enabled()
    return SessionOut(admin=enabled and security.is_admin(request), admin_enabled=enabled)


@router.post("/auth/login", tags=["auth"])
def login(body: LoginIn, request: Request, response: Response) -> SessionOut:
    if not security.admin_enabled():
        raise HTTPException(403, security.DISABLED)
    if not security.origin_allowed(request):
        raise HTTPException(403, "This origin is not allowed.")
    if not security.token_matches(body.token.strip().encode("utf-8", "replace")):
        raise HTTPException(401, "That token is not correct.")
    forwarded = get_settings().trust_proxy_headers and request.headers.get("x-forwarded-proto")
    response.set_cookie(
        security.COOKIE, security.issue_session(), max_age=security.SESSION_SECONDS, httponly=True,
        samesite="strict", secure=(forwarded or request.url.scheme) == "https", path="/api",
    )
    return SessionOut(admin=True, admin_enabled=True)


@router.post("/auth/logout", tags=["auth"], status_code=204)
def logout(request: Request, response: Response) -> None:
    if security.origin_allowed(request):
        security.revoke_session(request.cookies.get(security.COOKIE, ""))
    response.delete_cookie(security.COOKIE, path="/api", httponly=True, samesite="strict")
