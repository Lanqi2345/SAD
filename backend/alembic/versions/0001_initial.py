"""Initial TripWise schema and pgvector support."""

from alembic import op

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute("""
CREATE TABLE places (
	id VARCHAR(80) NOT NULL, 
	city VARCHAR(40) NOT NULL, 
	name VARCHAR(120) NOT NULL, 
	category VARCHAR(60) NOT NULL, 
	aliases JSONB NOT NULL, 
	map_poi VARCHAR(80), 
	minimum_stay INTEGER NOT NULL, 
	suggested_stay INTEGER NOT NULL, 
	PRIMARY KEY (id)
)
    """)
    op.execute("""
CREATE INDEX ix_places_city ON places (city)
    """)
    op.execute("""
CREATE TABLE users (
	id VARCHAR(36) NOT NULL, 
	email VARCHAR(254) NOT NULL, 
	nickname VARCHAR(60) NOT NULL, 
	password_hash TEXT NOT NULL, 
	admin BOOLEAN NOT NULL, 
	active BOOLEAN NOT NULL, 
	preferences JSONB NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (email)
)
    """)
    op.execute("""
CREATE TABLE audit_events (
	id VARCHAR(36) NOT NULL, 
	actor_id VARCHAR(36) NOT NULL, 
	action VARCHAR(40) NOT NULL, 
	resource VARCHAR(80) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(actor_id) REFERENCES users (id)
)
    """)
    op.execute("""
CREATE INDEX ix_audit_events_actor_id ON audit_events (actor_id)
    """)
    op.execute("""
CREATE TABLE favorites (
	user_id VARCHAR(36) NOT NULL, 
	place_id VARCHAR(80) NOT NULL, 
	PRIMARY KEY (user_id, place_id), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
	FOREIGN KEY(place_id) REFERENCES places (id)
)
    """)
    op.execute("""
CREATE TABLE feedback (
	id VARCHAR(36) NOT NULL, 
	user_id VARCHAR(36) NOT NULL, 
	place_id VARCHAR(80) NOT NULL, 
	content TEXT NOT NULL, 
	resolved BOOLEAN NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id), 
	FOREIGN KEY(place_id) REFERENCES places (id)
)
    """)
    op.execute("""
CREATE TABLE knowledge_documents (
	id VARCHAR(36) NOT NULL, 
	place_id VARCHAR(80) NOT NULL, 
	title VARCHAR(160) NOT NULL, 
	content TEXT NOT NULL, 
	source VARCHAR(500) NOT NULL, 
	version INTEGER NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	valid_from DATE, 
	valid_to DATE, 
	verified BOOLEAN NOT NULL, 
	facts JSONB NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (place_id, source, version), 
	FOREIGN KEY(place_id) REFERENCES places (id)
)
    """)
    op.execute("""
CREATE INDEX ix_knowledge_documents_place_id ON knowledge_documents (place_id)
    """)
    op.execute("""
CREATE TABLE sessions (
	digest VARCHAR(64) NOT NULL, 
	user_id VARCHAR(36) NOT NULL, 
	expires_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (digest), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
)
    """)
    op.execute("""
CREATE INDEX ix_sessions_expires_at ON sessions (expires_at)
    """)
    op.execute("""
CREATE INDEX ix_sessions_user_id ON sessions (user_id)
    """)
    op.execute("""
CREATE TABLE trips (
	id VARCHAR(36) NOT NULL, 
	owner_id VARCHAR(36) NOT NULL, 
	name VARCHAR(60) NOT NULL, 
	city VARCHAR(40) NOT NULL, 
	first DATE NOT NULL, 
	last DATE NOT NULL, 
	preferences JSONB NOT NULL, 
	input_revision INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	CHECK (last >= first AND last - first <= 6), 
	FOREIGN KEY(owner_id) REFERENCES users (id)
)
    """)
    op.execute("""
CREATE INDEX ix_trips_owner_id ON trips (owner_id)
    """)
    op.execute("""
CREATE TABLE confirmations (
	trip_id VARCHAR(36) NOT NULL, 
	key VARCHAR(80) NOT NULL, 
	digest VARCHAR(64) NOT NULL, 
	revision INTEGER NOT NULL, 
	PRIMARY KEY (trip_id, key), 
	FOREIGN KEY(trip_id) REFERENCES trips (id) ON DELETE CASCADE
)
    """)
    op.execute("""
CREATE TABLE generation_jobs (
	id VARCHAR(36) NOT NULL, 
	trip_id VARCHAR(36) NOT NULL, 
	input_revision INTEGER NOT NULL, 
	revision INTEGER NOT NULL, 
	status VARCHAR(24) NOT NULL, 
	result JSONB NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(trip_id) REFERENCES trips (id) ON DELETE CASCADE
)
    """)
    op.execute("""
CREATE INDEX ix_generation_jobs_trip_id ON generation_jobs (trip_id)
    """)
    op.execute("""
CREATE TABLE knowledge_chunks (
	document_id VARCHAR(36) NOT NULL, 
	position INTEGER NOT NULL, 
	text TEXT NOT NULL, 
	model VARCHAR(100) NOT NULL, 
	embedding VECTOR(512) NOT NULL, 
	PRIMARY KEY (document_id, position), 
	FOREIGN KEY(document_id) REFERENCES knowledge_documents (id) ON DELETE CASCADE
)
    """)
    op.execute("""
CREATE TABLE plan_snapshots (
	trip_id VARCHAR(36) NOT NULL, 
	kind VARCHAR(6) NOT NULL, 
	revision INTEGER NOT NULL, 
	input_revision INTEGER NOT NULL, 
	days JSONB NOT NULL, 
	report JSONB NOT NULL, 
	guide JSONB, 
	confirmed_at TIMESTAMP WITH TIME ZONE, 
	PRIMARY KEY (trip_id, kind), 
	CHECK (kind IN ('draft','formal')), 
	FOREIGN KEY(trip_id) REFERENCES trips (id) ON DELETE CASCADE
)
    """)
    op.execute("""
CREATE TABLE trip_places (
	trip_id VARCHAR(36) NOT NULL, 
	place_id VARCHAR(80) NOT NULL, 
	kind VARCHAR(12) NOT NULL, 
	PRIMARY KEY (trip_id, place_id), 
	CHECK (kind IN ('required','preferred')), 
	FOREIGN KEY(trip_id) REFERENCES trips (id) ON DELETE CASCADE, 
	FOREIGN KEY(place_id) REFERENCES places (id)
)
    """)
    op.execute("CREATE INDEX ix_knowledge_embedding_cosine ON knowledge_chunks USING hnsw (embedding vector_cosine_ops)")


def downgrade():
    op.drop_table("trip_places")
    op.drop_table("plan_snapshots")
    op.drop_table("knowledge_chunks")
    op.drop_table("generation_jobs")
    op.drop_table("confirmations")
    op.drop_table("trips")
    op.drop_table("sessions")
    op.drop_table("knowledge_documents")
    op.drop_table("feedback")
    op.drop_table("favorites")
    op.drop_table("audit_events")
    op.drop_table("users")
    op.drop_table("places")
