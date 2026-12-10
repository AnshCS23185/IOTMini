import os
import sys

# Add the parent directory to sys.path to allow importing from 'app'
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import text
from app.database import engine, Base, SessionLocal
# Import all models to ensure they are registered with Base
from app.models.user import User
from app.models.site import Site
from app.models.rbac import Role, Permission, RolePermission, UserSite, AuditLog
from app.models.organization import Organization
from app.core.rbac_seed import seed_rbac, backfill_user_roles_and_sites

def run_migration():
    print("Starting RBAC migration...")
    
    # 1. Create tables
    print("Creating tables...")
    Base.metadata.create_all(bind=engine)
    
    db = SessionLocal()
    try:
        # Add role_id to users if it doesn't exist
        print("Checking if role_id exists on users...")
        try:
            db.execute(text("ALTER TABLE users ADD COLUMN role_id INTEGER REFERENCES roles(id)"))
            db.commit()
            print("Added role_id to users table.")
        except Exception:
            db.rollback()
            print("role_id already exists or could not be added.")

        print("Seeding roles and permissions...")
        roles = seed_rbac(db)

        print("Migrating existing users to new roles and creating UserSite mappings...")
        backfill_user_roles_and_sites(db, roles)
        
        db.commit()
        print("RBAC Migration completed successfully!")
        
    except Exception as e:
        db.rollback()
        print(f"Migration failed: {e}")
    finally:
        db.close()

if __name__ == "__main__":
    run_migration()
