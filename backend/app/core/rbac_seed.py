from sqlalchemy.orm import Session
from app.models.rbac import Role, Permission, UserSite
from app.models.user import User
from app.models.site import Site

ROLE_DEFINITIONS = [
    {"name": "ADMIN", "description": "Solar Product Seller / PanelIQ Administrator"},
    {"name": "USER", "description": "Solar Product Buyer / Customer"},
    {"name": "VIEWER", "description": "Read-Only Solar Monitor"},
]

ADMIN_PERMISSIONS = [
    "DASHBOARD_VIEW", "USER_VIEW", "USER_CREATE", "USER_UPDATE", "USER_DELETE",
    "SITE_VIEW", "SITE_CREATE", "SITE_UPDATE", "SITE_DELETE",
    "PANEL_VIEW", "PANEL_CREATE", "PANEL_UPDATE", "PANEL_DELETE", "PANEL_CONTROL",
    "DIAGNOSTICS_VIEW", "DIAGNOSTICS_RUN",
    "REPORT_VIEW", "REPORT_EXPORT",
    "SETTINGS_VIEW", "SETTINGS_UPDATE",
]

USER_PERMISSIONS = [
    "DASHBOARD_VIEW", "SITE_VIEW", "PANEL_VIEW", "REPORT_VIEW",
    "PANEL_CONTROL", "DIAGNOSTICS_VIEW", "DIAGNOSTICS_RUN",
]

VIEWER_PERMISSIONS = [
    "DASHBOARD_VIEW", "SITE_VIEW", "PANEL_VIEW", "REPORT_VIEW",
    "DIAGNOSTICS_VIEW",
]


def seed_rbac(db: Session) -> dict[str, Role]:
    """Ensure default roles, permissions, and role-permission mappings exist."""
    roles: dict[str, Role] = {}
    for rd in ROLE_DEFINITIONS:
        role = db.query(Role).filter(Role.name == rd["name"]).first()
        if not role:
            role = Role(name=rd["name"], description=rd["description"])
            db.add(role)
            db.flush()
        roles[role.name] = role

    all_perm_names = set(ADMIN_PERMISSIONS + USER_PERMISSIONS + VIEWER_PERMISSIONS)
    permissions: dict[str, Permission] = {}
    for p_name in all_perm_names:
        perm = db.query(Permission).filter(Permission.name == p_name).first()
        if not perm:
            perm = Permission(name=p_name, description=f"Allows {p_name}")
            db.add(perm)
            db.flush()
        permissions[p_name] = perm

    role_perm_map = {
        "ADMIN": ADMIN_PERMISSIONS,
        "USER": USER_PERMISSIONS,
        "VIEWER": VIEWER_PERMISSIONS,
    }
    for role_name, perm_list in role_perm_map.items():
        role = roles[role_name]
        existing_names = {p.name for p in role.permissions}
        target_names = set(perm_list)
        if existing_names != target_names:
            role.permissions = [permissions[p_name] for p_name in perm_list]

    db.flush()
    return roles


def backfill_user_roles_and_sites(db: Session, roles: dict[str, Role]) -> None:
    """Attach role_id for legacy users missing it and map org sites for non-admin users."""
    users = db.query(User).all()
    for user in users:
        role_str = (user.role or "USER").upper()
        if role_str not in roles:
            role_str = "USER"
        if user.role_id != roles[role_str].id:
            user.role_id = roles[role_str].id

        if role_str in ("USER", "VIEWER") and user.organization_id:
            sites = db.query(Site).filter(Site.organization_id == user.organization_id).all()
            for site in sites:
                mapping = db.query(UserSite).filter(
                    UserSite.user_id == user.id,
                    UserSite.site_id == site.id,
                ).first()
                if not mapping:
                    db.add(UserSite(user_id=user.id, site_id=site.id))
