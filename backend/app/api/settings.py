from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from backend.app.api.deps import get_db
from backend.app.config import config_yaml
from backend.app.models import Setting
from backend.app.schemas import SettingsOut, SettingsUpdate

router = APIRouter(prefix="/settings", tags=["settings"])


@router.get("", response_model=SettingsOut)
def get_settings(db: Session = Depends(get_db)):
    overrides = {s.key: s.value for s in db.query(Setting).all()}

    def merge(base: dict, extra: dict) -> dict:
        out = dict(base)
        for k, v in extra.items():
            out[k] = v
        return out

    return SettingsOut(config=merge(config_yaml, overrides or {}))


@router.patch("", response_model=SettingsOut)
def update_setting(payload: SettingsUpdate, db: Session = Depends(get_db)):
    setting = db.query(Setting).filter(Setting.key == payload.key).first()
    if setting:
        setting.value = payload.value
    else:
        db.add(Setting(key=payload.key, value=payload.value))
    db.commit()
    return get_settings(db)
