"""Administrative endpoints for user RBAC, provider overrides, and audit logs."""

from __future__ import annotations

from typing import Any, cast

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_llm_gateway
from app.core.exceptions import NotFoundError
from app.core.gateway.router import LLMGateway
from app.core.security import record_audit_log, require_roles
from app.db.session import get_db_session
from app.models.entities import AuditLog, User
from app.schemas.auth import AdminProviderOverrideRequest, AdminUserUpdateRequest, UserResponse
from app.schemas.common import PaginatedResponse
from app.schemas.contracts import UserRole

router = APIRouter(prefix="/admin", tags=["Administration"])


@router.get(
    "/users",
    response_model=PaginatedResponse[UserResponse],
    summary="List platform users (admin only)",
)
async def list_users(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    _admin: User = Depends(require_roles("admin")),
    session: AsyncSession = Depends(get_db_session),
) -> PaginatedResponse[UserResponse]:
    total = (await session.execute(select(func.count(User.id)))).scalar_one()
    users = (
        (
            await session.execute(
                select(User).order_by(User.created_at.desc()).limit(limit).offset(offset)
            )
        )
        .scalars()
        .all()
    )
    items = [
        UserResponse(
            id=u.id,
            email=u.email,
            full_name=u.full_name,
            role=cast(UserRole, u.role),
            is_active=u.is_active,
            created_at=u.created_at,
        )
        for u in users
    ]
    return PaginatedResponse(items=items, total=total, limit=limit, offset=offset)


@router.patch(
    "/users/{user_id}",
    response_model=UserResponse,
    summary="Update user role or active status (admin only)",
)
async def update_user(
    user_id: str,
    payload: AdminUserUpdateRequest,
    request: Request,
    admin_user: User = Depends(require_roles("admin")),
    session: AsyncSession = Depends(get_db_session),
) -> UserResponse:
    user = (await session.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if user is None:
        raise NotFoundError(f"User '{user_id}' not found.")
    if payload.role is not None:
        user.role = payload.role
    if payload.is_active is not None:
        user.is_active = payload.is_active
    await record_audit_log(
        session,
        action="admin.user_updated",
        resource_type="user",
        resource_id=user.id,
        user_id=admin_user.id,
        details={"role": user.role, "is_active": user.is_active},
        request=request,
    )
    await session.commit()
    await session.refresh(user)
    return UserResponse(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=cast(UserRole, user.role),
        is_active=user.is_active,
        created_at=user.created_at,
    )


@router.get(
    "/providers",
    summary="Inspect configured provider chains, circuit breakers, and daily quota usage",
)
async def get_providers(
    _admin: User = Depends(require_roles("admin")),
    gateway: LLMGateway = Depends(get_llm_gateway),
) -> dict[str, Any]:
    return {
        "embedding_policy": gateway.config.embedding_policy.model_dump(mode="json"),
        "capabilities": [c.model_dump(mode="json") for c in gateway.get_health_summary()],
    }


@router.post(
    "/providers/probe",
    summary="Run minimal IT-01 health probes across configured providers",
)
async def probe_providers(
    _admin: User = Depends(require_roles("admin")),
    gateway: LLMGateway = Depends(get_llm_gateway),
) -> dict[str, Any]:
    results = await gateway.probe_all_providers()
    return {"results": results}


@router.post(
    "/providers/{capability}/override",
    summary="Disable, reorder, or force a provider for a capability (FR-G-11)",
)
async def override_provider(
    capability: str,
    payload: AdminProviderOverrideRequest,
    request: Request,
    admin_user: User = Depends(require_roles("admin")),
    gateway: LLMGateway = Depends(get_llm_gateway),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    if capability not in gateway.config.capabilities:
        raise NotFoundError(f"Unknown capability '{capability}'.")
    gateway.override_capability(
        capability,
        disable_providers=payload.disable_providers,
        enable_providers=payload.enable_providers,
        force_provider=payload.force_provider,
        clear_force=payload.clear_force,
        order=payload.order,
        reset_circuits=payload.reset_circuits,
    )
    await record_audit_log(
        session,
        action="admin.provider_override",
        resource_type="provider_capability",
        resource_id=capability,
        user_id=admin_user.id,
        details=payload.model_dump(mode="json"),
        request=request,
    )
    await session.commit()
    return {
        "capability": capability,
        "status": [
            c.model_dump(mode="json")
            for c in gateway.get_health_summary()
            if c.capability == capability
        ],
    }


@router.get(
    "/audit-logs",
    summary="List recent security and action audit logs (admin only)",
)
async def list_audit_logs(
    search: str = "",
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    _admin: User = Depends(require_roles("admin")),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    filters = []
    if search.strip():
        from sqlalchemy import or_

        filters.append(
            or_(
                *(
                    func.lower(col).contains(search.strip().lower(), autoescape=True)
                    for col in (
                        AuditLog.action,
                        AuditLog.resource_type,
                        AuditLog.resource_id,
                        func.coalesce(AuditLog.user_id, "System"),
                        AuditLog.project_id,
                    )
                )
            )
        )
    total = (await session.execute(select(func.count(AuditLog.id)).where(*filters))).scalar_one()
    logs = (
        (
            await session.execute(
                select(AuditLog)
                .where(*filters)
                .order_by(AuditLog.created_at.desc())
                .limit(limit)
                .offset(offset)
            )
        )
        .scalars()
        .all()
    )
    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "items": [
            {
                "id": entry.id,
                "user_id": entry.user_id,
                "project_id": entry.project_id,
                "action": entry.action,
                "resource_type": entry.resource_type,
                "resource_id": entry.resource_id,
                "details": entry.details,
                "ip_address": entry.ip_address,
                "created_at": entry.created_at.isoformat(),
            }
            for entry in logs
        ],
    }
