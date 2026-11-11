import os
import shutil
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, UploadFile, File, Form, Depends
from sqlmodel import Session

from app.services.cv_service import predict_defect
from app.services.qdn_service import evaluate_qdn_requirement
from app.db.database import get_session
from app.db.models import Inspection, QDNRecord
from app.schemas.prediction import PredictionResponse

router = APIRouter(
    prefix="/predict",
    tags=["Prediction"]
)

UPLOAD_DIR = "app/uploads"


@router.post("/", response_model=PredictionResponse)
async def predict_image(
    file: UploadFile = File(...),
    lot_id: str = Form(...),
    machine_id: str = Form(...),
    session: Session = Depends(get_session)
):
    os.makedirs(UPLOAD_DIR, exist_ok=True)

    # Never trust the client filename: it can contain "../" and collide with
    # earlier uploads. Store under a unique server-generated name instead.
    original_name = Path(file.filename or "upload").name
    suffix = Path(original_name).suffix.lower()
    file_path = os.path.join(UPLOAD_DIR, f"{uuid4().hex}{suffix}")

    with open(file_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)

    prediction = predict_defect(original_name)
    qdn_result = evaluate_qdn_requirement(prediction)

    inspection = Inspection(
        lot_id=lot_id,
        machine_id=machine_id,
        image_path=file_path,
        defect_type=prediction["defect_type"],
        confidence=prediction["confidence"],
        status=prediction["status"]
    )

    session.add(inspection)
    session.commit()
    session.refresh(inspection)

    qdn_record = None

    if qdn_result["qdn_required"]:
        qdn_record = QDNRecord(
            inspection_id=inspection.id,
            lot_id=lot_id,
            machine_id=machine_id,
            reason=qdn_result["reason"],
            containment_status=qdn_result["containment_status"]
        )

        session.add(qdn_record)
        session.commit()
        session.refresh(qdn_record)

    return {
        "message": "Inspection completed and saved",
        "inspection_id": inspection.id,
        "lot_id": lot_id,
        "machine_id": machine_id,
        "image_path": file_path,
        "prediction": prediction,
        "qdn": qdn_result,
        "qdn_record_id": qdn_record.id if qdn_record else None
    }