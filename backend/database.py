import os
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker
from models import Base

DB_PATH = os.path.join(os.path.dirname(__file__), "road_construction.db")
DATABASE_URL = os.environ.get("BUILDTRACK_AI_DATABASE_URL", f"sqlite:///{DB_PATH}")

engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

def init_db():
    Base.metadata.create_all(bind=engine)
    # Backfill newly added nullable/default User columns on existing SQLite DBs
    try:
        inspector = inspect(engine)
        if "users" in inspector.get_table_names():
            cols = {col["name"] for col in inspector.get_columns("users")}
            with engine.begin() as conn:
                if "skill" not in cols:
                    conn.execute(text("ALTER TABLE users ADD COLUMN skill VARCHAR(100) DEFAULT 'Helper'"))
                if "phone" not in cols:
                    conn.execute(text("ALTER TABLE users ADD COLUMN phone VARCHAR(50)"))
    except Exception:
        pass

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
