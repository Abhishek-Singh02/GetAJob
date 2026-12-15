import shutil
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.orm import Session

from backend.app.api.deps import get_db
from backend.app.models import Company, Contact
from backend.app.schemas import ImportRequest, ImportResult

router = APIRouter(prefix="/import", tags=["import"])

IMPORTS_DIR = Path(__file__).resolve().parents[3] / "data" / "imports"
IMPORTS_DIR.mkdir(parents=True, exist_ok=True)


@router.post("/contacts", response_model=ImportResult)
async def import_contacts(
    file: UploadFile = File(...),
    column_mapping_json: str = Form(...),
    db: Session = Depends(get_db),
):
    import json

    from backend.app.services import importer

    try:
        column_mapping = json.loads(column_mapping_json)
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="column_mapping_json is not valid JSON")
    for required in ("company", "email"):
        if required not in column_mapping:
            raise HTTPException(status_code=400, detail=f"column_mapping missing '{required}'")

    suffix = Path(file.filename or "sheet.xlsx").suffix or ".xlsx"
    dest = IMPORTS_DIR / f"upload{suffix}"
    with dest.open("wb") as f:
        shutil.copyfileobj(file.file, f)

    try:
        result = importer.import_hr_sheet(str(dest), column_mapping)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"Import failed: {e}")

    return ImportResult(**result)


@router.get("/summary")
def import_summary(db: Session = Depends(get_db)):
    return {
        "companies": db.query(Company).count(),
        "contacts": db.query(Contact).count(),
        "valid_contacts": db.query(Contact).filter(Contact.email_valid.is_(True)).count(),
    }
