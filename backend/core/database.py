import os

from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

# DATA_DIR lets a host mount a persistent volume for the SQLite file.
# Defaults to the backend folder so local development behaves as before.
DATA_DIR = os.environ.get("DATA_DIR", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

DEFAULT_SQLITE_URL = f"sqlite:///{os.path.join(DATA_DIR, 'restaurant_data.db')}"

SQLALCHEMY_DATABASE_URL = os.environ.get("DATABASE_URL", DEFAULT_SQLITE_URL)

# Render/Heroku hand out "postgres://" URLs, which SQLAlchemy 2.x no longer accepts.
if SQLALCHEMY_DATABASE_URL.startswith("postgres://"):
    SQLALCHEMY_DATABASE_URL = SQLALCHEMY_DATABASE_URL.replace("postgres://", "postgresql://", 1)

if SQLALCHEMY_DATABASE_URL.startswith("sqlite"):
    os.makedirs(DATA_DIR, exist_ok=True)
    engine = create_engine(
        SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False}
    )
else:
    # pool_pre_ping avoids stale connections when a managed DB drops idle sockets.
    engine = create_engine(SQLALCHEMY_DATABASE_URL, pool_pre_ping=True)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
