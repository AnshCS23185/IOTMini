from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy import desc
from typing import List, Optional
from app.database import get_db
from app.core.dependencies import get_current_active_user
from app.core.permissions import check_panel_access, check_site_access, require_permission
from app.models.user import User
from app.models.panel import Panel
from app.models.site import Site
from app.models.rbac import UserSite
from app.models.diagnostics import DiagnosticRecord, Alert
from app.schemas.diagnostics import DiagnosticResponse, AlertResponse, AnalyticsResponse, TrendResponse, TrendDataPoint, FaultFrequency, PanelAlertSummary, SiteAlertSummary
from datetime import datetime, timezone, timedelta
from sqlalchemy import func
from app.services.diagnostic_service import DiagnosticService

router = APIRouter(tags=["Diagnostics & Alerts"])


def _to_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _scope_alerts_query(query, current_user: User, db: Session):
    is_admin = bool(current_user.role_rel and current_user.role_rel.name == "ADMIN")
    if is_admin:
        return query
    user_sites = db.query(UserSite.site_id).filter(UserSite.user_id == current_user.id).subquery()
    return query.join(Site).filter(
        Alert.site_id.in_(user_sites),
        Site.organization_id == current_user.organization_id,
    )

@router.get("/panels/{panel_id}/diagnostics", response_model=DiagnosticResponse)
async def get_latest_diagnostic(panel_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("DIAGNOSTICS_VIEW"))):
    panel = db.query(Panel).filter(Panel.id == panel_id).first()
    if not panel:
        raise HTTPException(status_code=404, detail="Panel not found")
    check_panel_access(current_user, panel, db)

    record = db.query(DiagnosticRecord).filter(
        DiagnosticRecord.panel_id == panel_id
    ).order_by(desc(DiagnosticRecord.timestamp)).first()

    if not record:
        raise HTTPException(status_code=404, detail="No diagnostics found for this panel")
    return record

@router.get("/panels/{panel_id}/diagnostics/history", response_model=List[DiagnosticResponse])
async def get_diagnostic_history(panel_id: int, limit: int = 50, db: Session = Depends(get_db), current_user: User = Depends(require_permission("DIAGNOSTICS_VIEW"))):
    panel = db.query(Panel).filter(Panel.id == panel_id).first()
    if not panel:
        raise HTTPException(status_code=404, detail="Panel not found")
    check_panel_access(current_user, panel, db)

    records = db.query(DiagnosticRecord).filter(
        DiagnosticRecord.panel_id == panel_id
    ).order_by(desc(DiagnosticRecord.timestamp)).limit(limit).all()

    return records

@router.get("/sites/{site_id}/alerts", response_model=List[AlertResponse])
async def get_site_alerts(site_id: int, active_only: bool = True, db: Session = Depends(get_db), current_user: User = Depends(require_permission("DIAGNOSTICS_VIEW"))):
    site = db.query(Site).filter(Site.id == site_id).first()
    if not site:
        raise HTTPException(status_code=404, detail="Site not found")
    check_site_access(current_user, site, db)

    query = db.query(Alert).filter(Alert.site_id == site_id)
    if active_only:
        query = query.filter(Alert.status == "ACTIVE")
    
    return query.order_by(desc(Alert.updated_at)).all()

@router.get("/panels/{panel_id}/alerts", response_model=List[AlertResponse])
async def get_panel_alerts(panel_id: int, active_only: bool = True, db: Session = Depends(get_db), current_user: User = Depends(require_permission("DIAGNOSTICS_VIEW"))):
    panel = db.query(Panel).filter(Panel.id == panel_id).first()
    if not panel:
        raise HTTPException(status_code=404, detail="Panel not found")
    check_panel_access(current_user, panel, db)

    query = db.query(Alert).filter(Alert.panel_id == panel_id)
    if active_only:
        query = query.filter(Alert.status == "ACTIVE")
    
    return query.order_by(desc(Alert.updated_at)).all()

@router.post("/panels/{panel_id}/diagnostics/run", response_model=DiagnosticResponse)
async def run_diagnostic(panel_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("DIAGNOSTICS_RUN"))):
    panel = db.query(Panel).filter(Panel.id == panel_id).first()
    if not panel:
        raise HTTPException(status_code=404, detail="Panel not found")
    check_panel_access(current_user, panel, db)

    return await DiagnosticService.evaluate_panel(panel, db)


@router.patch("/alerts/{alert_id}/acknowledge", response_model=AlertResponse)
async def acknowledge_alert(alert_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("DIAGNOSTICS_RUN"))):
    alert = db.query(Alert).filter(Alert.id == alert_id).first()
    if not alert:
        raise HTTPException(status_code=404, detail="Alert not found")
        
    check_site_access(current_user, alert.site, db)
    
    if alert.status != "ACTIVE":
        raise HTTPException(status_code=400, detail="Only ACTIVE alerts can be acknowledged")
    if not alert.acknowledged_at:
        alert.acknowledged_at = datetime.now(timezone.utc)
        alert.acknowledged_by_id = current_user.id
        db.commit()
        db.refresh(alert)
        
    return alert

@router.patch("/alerts/{alert_id}/resolve", response_model=AlertResponse)
async def resolve_alert(alert_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("DIAGNOSTICS_RUN"))):
    alert = db.query(Alert).filter(Alert.id == alert_id).first()
    if not alert:
        raise HTTPException(status_code=404, detail="Alert not found")
        
    check_site_access(current_user, alert.site, db)
    
    if alert.status == "ACTIVE":
        alert.status = "RESOLVED"
        alert.resolved_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(alert)
        
    return alert

@router.get("/alerts/history", response_model=List[AlertResponse])
async def get_alert_history(
    site_id: Optional[int] = None,
    panel_id: Optional[int] = None,
    status: Optional[str] = None,
    severity: Optional[str] = None,
    ack_state: Optional[str] = None,
    fault_type: Optional[str] = None,
    days: Optional[int] = None,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("DIAGNOSTICS_VIEW"))
):
    query = _scope_alerts_query(db.query(Alert), current_user, db)
        
    if site_id:
        query = query.filter(Alert.site_id == site_id)
    if panel_id:
        query = query.filter(Alert.panel_id == panel_id)
    if status and status != 'ALL':
        query = query.filter(Alert.status == status)
    if severity and severity != 'ALL':
        query = query.filter(Alert.severity == severity)
    if ack_state == 'ACKNOWLEDGED':
        query = query.filter(Alert.acknowledged_at.isnot(None))
    elif ack_state == 'UNACKNOWLEDGED':
        query = query.filter(Alert.acknowledged_at.is_(None))
    if fault_type and fault_type != 'ALL':
        query = query.filter(Alert.fault_type == fault_type)
    if days:
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        query = query.filter(Alert.first_detected_at >= cutoff)
        
    return query.order_by(desc(Alert.updated_at)).limit(limit).all()

@router.get("/alerts/analytics", response_model=AnalyticsResponse)
async def get_alert_analytics(
    days: Optional[int] = None,
    site_id: Optional[int] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("DIAGNOSTICS_VIEW"))
):
    base_query = _scope_alerts_query(db.query(Alert), current_user, db)
        
    if site_id:
        base_query = base_query.filter(Alert.site_id == site_id)
        
    if days:
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        base_query = base_query.filter(Alert.first_detected_at >= cutoff)
        
    alerts = base_query.all()
    
    total = len(alerts)
    active = sum(1 for a in alerts if a.status == 'ACTIVE')
    resolved = sum(1 for a in alerts if a.status == 'RESOLVED')
    critical = sum(1 for a in alerts if a.severity == 'CRITICAL')
    warning = sum(1 for a in alerts if a.severity == 'WARNING')
    info = sum(1 for a in alerts if a.severity == 'INFO')
    
    resolved_times = [
        (_to_utc(a.resolved_at) - _to_utc(a.first_detected_at)).total_seconds() / 60
        for a in alerts if a.status == 'RESOLVED' and a.resolved_at and a.first_detected_at
    ]
    avg_res = sum(resolved_times) / len(resolved_times) if resolved_times else None
    fastest = min(resolved_times) if resolved_times else None
    
    now_utc = datetime.now(timezone.utc)
    active_times = [
        (now_utc - _to_utc(a.first_detected_at)).total_seconds() / 60
        for a in alerts if a.status == 'ACTIVE' and a.first_detected_at
    ]
    longest = max(active_times) if active_times else None
    
    from collections import Counter
    fault_counts = Counter(a.fault_type for a in alerts)
    fault_dist = [FaultFrequency(fault_type=k, count=v) for k, v in sorted(fault_counts.items(), key=lambda x: x[1], reverse=True)]
    
    panel_alerts = {}
    for a in alerts:
        if a.panel_id not in panel_alerts:
            panel_alerts[a.panel_id] = {"active": 0, "resolved": 0}
        if a.status == 'ACTIVE':
            panel_alerts[a.panel_id]["active"] += 1
        else:
            panel_alerts[a.panel_id]["resolved"] += 1
            
    panel_summaries = [
        PanelAlertSummary(panel_id=pid, active_alerts=v["active"], resolved_alerts=v["resolved"], total_alerts=v["active"] + v["resolved"])
        for pid, v in panel_alerts.items()
    ]
    panel_summaries.sort(key=lambda x: x.active_alerts, reverse=True)
    panel_summaries = panel_summaries[:10]
    
    return AnalyticsResponse(
        total_alerts=total,
        active_alerts=active,
        resolved_alerts=resolved,
        critical_alerts=critical,
        warning_alerts=warning,
        info_alerts=info,
        avg_resolution_time_minutes=avg_res,
        fastest_recovery_minutes=fastest,
        longest_active_minutes=longest,
        fault_distribution=fault_dist,
        panel_summaries=panel_summaries,
        site_summaries=[]
    )

@router.get("/alerts/analytics/trend", response_model=TrendResponse)
async def get_alert_trend(
    days: int = 7,
    site_id: Optional[int] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("DIAGNOSTICS_VIEW"))
):
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    
    alerts_query = _scope_alerts_query(db.query(Alert), current_user, db)
        
    alerts_query = alerts_query.filter(Alert.first_detected_at >= cutoff)
    if site_id:
        alerts_query = alerts_query.filter(Alert.site_id == site_id)
        
    alerts = alerts_query.all()
    
    trend_dict = {}
    for i in range(days):
        d = (datetime.now(timezone.utc) - timedelta(days=i)).strftime('%Y-%m-%d')
        trend_dict[d] = {"critical": 0, "warning": 0, "info": 0}
        
    for a in alerts:
        d = a.first_detected_at.strftime('%Y-%m-%d')
        if d in trend_dict:
            if a.severity == "CRITICAL":
                trend_dict[d]["critical"] += 1
            elif a.severity == "WARNING":
                trend_dict[d]["warning"] += 1
            elif a.severity == "INFO":
                trend_dict[d]["info"] += 1
                
    trends = [
        TrendDataPoint(date=k, critical=v["critical"], warning=v["warning"], info=v["info"], total=v["critical"] + v["warning"] + v["info"])
        for k, v in sorted(trend_dict.items())
    ]
    return TrendResponse(trends=trends, days=days)
