from backend.app.main import get_db_session
from backend.app.models.entities import STTTelemetry
from sqlmodel import select

with get_db_session() as session:
    telem_list = session.exec(select(STTTelemetry).order_by(STTTelemetry.created_at.desc()).limit(20)).all()
    for t in telem_list:
        print(f"[{t.created_at}] session: {t.session_id} | raw: '{t.raw_transcript}' | norm: '{t.corrected_transcript}'")
