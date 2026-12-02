from __future__ import annotations
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.entities import Asset, GeographicLocation, User
from app.schemas.schemas import AssetCreate, AssetOut, AssetUpdate
from app.services.security import get_current_user, log_audit, require_permission

router = APIRouter(prefix="/api/assets", tags=["Infrastructure Assets"])


def _sync_geom(asset: Asset, db: Session) -> None:
    if asset.lat is not None and asset.lng is not None:
        wkt = f"SRID=4326;POINT({asset.lng} {asset.lat})"
        asset.geom = wkt
        geo = db.query(GeographicLocation).filter(GeographicLocation.asset_id == asset.id).first()
        if geo:
            geo.latitude = asset.lat
            geo.longitude = asset.lng
            geo.geom = wkt
            geo.region = asset.location
        else:
            db.add(GeographicLocation(asset_id=asset.id, latitude=asset.lat, longitude=asset.lng, geom=wkt, region=asset.location, severity_index=-1))


@router.get("", response_model=list[AssetOut])
def list_assets(
    type: str | None = None,
    q: str | None = None,
    current: User = Depends(require_permission("assets:read")),
    db: Session = Depends(get_db),
):
    query = db.query(Asset)
    if type:
        query = query.filter(Asset.type == type)
    rows = query.order_by(Asset.id.asc()).all()
    if q:
        ql = q.lower()
        rows = [a for a in rows if ql in (a.id + a.name + a.location).lower()]
    return [AssetOut.model_validate(a) for a in rows]


@router.get("/{asset_id}", response_model=AssetOut)
def get_asset(asset_id: str, current: User = Depends(require_permission("assets:read")), db: Session = Depends(get_db)):
    asset = db.query(Asset).filter(Asset.id == asset_id).first()
    if not asset:
        raise HTTPException(status_code=404, detail="Infrastructure asset not found.")
    return AssetOut.model_validate(asset)


@router.post("", response_model=AssetOut, status_code=status.HTTP_201_CREATED)
def create_asset(
    body: AssetCreate,
    request: Request,
    current: User = Depends(require_permission("assets:write")),
    db: Session = Depends(get_db),
):
    if body.id:
        if db.query(Asset).filter(Asset.id == body.id).first():
            raise HTTPException(status_code=409, detail=f"Asset {body.id} already exists.")
        asset_id = body.id
    else:
        existing_nums = [
            int(a.id.split("-")[1])
            for a in db.query(Asset.id).all()
            if a.id.startswith("INF-") and a.id.split("-")[1].isdigit()
        ]
        next_num = (max(existing_nums) + 1) if existing_nums else 1
        asset_id = f"INF-{next_num:03d}"

    asset = Asset(
        id=asset_id,
        name=body.name.strip(),
        type=body.type,
        location=body.location.strip(),
        lat=body.lat,
        lng=body.lng,
        year=body.year,
        material=body.material.strip(),
        department=body.department.strip(),
        frequency=body.frequency,
        history=body.history,
    )
    _sync_geom(asset, db)
    db.add(asset)
    db.commit()
    db.refresh(asset)
    log_audit(db, "ASSET_CREATED", "asset", asset.id, user=current, status_code=201, request=request)
    return AssetOut.model_validate(asset)


@router.put("/{asset_id}", response_model=AssetOut)
def update_asset(
    asset_id: str,
    body: AssetUpdate,
    request: Request,
    current: User = Depends(require_permission("assets:write")),
    db: Session = Depends(get_db),
):
    asset = db.query(Asset).filter(Asset.id == asset_id).first()
    if not asset:
        raise HTTPException(status_code=404, detail="Infrastructure asset not found.")
    for field, val in body.model_dump(exclude_unset=True).items():
        setattr(asset, field, val)
    _sync_geom(asset, db)
    db.commit()
    db.refresh(asset)
    log_audit(db, "ASSET_UPDATED", "asset", asset.id, user=current, request=request)
    return AssetOut.model_validate(asset)


@router.delete("/{asset_id}")
def delete_asset(
    asset_id: str,
    request: Request,
    current: User = Depends(require_permission("assets:write")),
    db: Session = Depends(get_db),
):
    asset = db.query(Asset).filter(Asset.id == asset_id).first()
    if not asset:
        raise HTTPException(status_code=404, detail="Infrastructure asset not found.")
    db.delete(asset)
    db.commit()
    log_audit(db, "ASSET_DELETED", "asset", asset_id, user=current, request=request)
    return {"ok": True, "deleted": asset_id}
