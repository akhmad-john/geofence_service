from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from typing import List
from datetime import datetime

from ..database import get_db
from ..models import GeoFence, DeviceState, GeoEvent
from ..schemas import (
    LocationCheckRequest,
    LocationCheckResponse,
    GeoFenceCreate,
    GeoFenceResponse,
)
from ..services.geofence_service import GeoFenceService
from ..services.message_service import message_service

router = APIRouter()


@router.post("/location-check", response_model=LocationCheckResponse)
async def check_device_location(
        location_data: LocationCheckRequest,
        db: AsyncSession = Depends(get_db)
):
    try:
        geofence_service = GeoFenceService(db, message_service)

        geofence_results, alerts_sent = await geofence_service.check_device_location(
            device_id=location_data.device_id,
            lat=location_data.lat,
            lon=location_data.lon
        )

        response = LocationCheckResponse(
            device_id=location_data.device_id,
            timestamp=datetime.utcnow(),
            lat=location_data.lat,
            lon=location_data.lon,
            geofence_results=geofence_results,
            alerts_sent=alerts_sent
        )

        return response

    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Location check failed: {str(e)}"
        )


@router.post("/geofences", response_model=GeoFenceResponse)
async def create_geofence(
        geofence_data: GeoFenceCreate,
        db: AsyncSession = Depends(get_db)
):
    try:
        if geofence_data.geometry_type == "circle":
            if not all([
                geofence_data.center_lat is not None,
                geofence_data.center_lon is not None,
                geofence_data.radius_km is not None
            ]):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Circle geofences require center_lat, center_lon, and radius_km"
                )

        elif geofence_data.geometry_type == "polygon":
            if not geofence_data.geometry:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Polygon geofences require geometry (GeoJSON)"
                )

        geofence = GeoFence(
            name=geofence_data.name,
            geometry_type=geofence_data.geometry_type,
            center_lat=geofence_data.center_lat,
            center_lon=geofence_data.center_lon,
            radius_km=geofence_data.radius_km,
            geometry=geofence_data.geometry
        )

        db.add(geofence)
        await db.commit()
        await db.refresh(geofence)

        return geofence

    except Exception as e:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to create geofence: {str(e)}"
        )


@router.get("/geofences", response_model=List[GeoFenceResponse])
async def list_geofences(
        active_only: bool = True,
        db: AsyncSession = Depends(get_db)
):
    query = select(GeoFence)
    if active_only:
        query = query.where(GeoFence.is_active == True)

    result = await db.execute(query)
    geofences = result.scalars().all()
    return geofences


@router.get("/geofences/{geofence_id}", response_model=GeoFenceResponse)
async def get_geofence(
        geofence_id: int,
        db: AsyncSession = Depends(get_db)
):
    query = select(GeoFence).where(GeoFence.id == geofence_id)
    result = await db.execute(query)
    geofence = result.scalar_one_or_none()

    if not geofence:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Geofence not found"
        )

    return geofence


@router.delete("/geofences/{geofence_id}")
async def delete_geofence(
        geofence_id: int,
        db: AsyncSession = Depends(get_db)
):
    query = select(GeoFence).where(GeoFence.id == geofence_id)
    result = await db.execute(query)
    geofence = result.scalar_one_or_none()

    if not geofence:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Geofence not found"
        )
    geofence.is_active = False
    await db.commit()

    return {"message": "Geofence deactivated successfully"}


@router.get("/devices/{device_id}/status")
async def get_device_status(
        device_id: str,
        db: AsyncSession = Depends(get_db)
):
    query = (
        select(DeviceState, GeoFence)
        .join(GeoFence)
        .where(DeviceState.device_id == device_id)
        .where(GeoFence.is_active == True)
    )

    result = await db.execute(query)
    device_states = result.all()

    if not device_states:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Device not found or no geofence states"
        )

    status_list = []
    for device_state, geofence in device_states:
        status_list.append({
            "geofence_id": geofence.id,
            "geofence_name": geofence.name,
            "is_inside": device_state.is_inside,
            "last_updated": device_state.last_updated,
            "last_location": {
                "lat": device_state.last_lat,
                "lon": device_state.last_lon
            }
        })

    return {
        "device_id": device_id,
        "geofence_states": status_list
    }


@router.get("/events/recent")
async def get_recent_events(
        limit: int = 50,
        db: AsyncSession = Depends(get_db)
):
    query = (
        select(GeoEvent, GeoFence)
        .join(GeoFence)
        .order_by(GeoEvent.timestamp.desc())
        .limit(limit)
    )

    result = await db.execute(query)
    events = result.all()

    event_list = []
    for geo_event, geofence in events:
        event_list.append({
            "id": geo_event.id,
            "device_id": geo_event.device_id,
            "geofence_name": geofence.name,
            "event_type": geo_event.event_type,
            "location": {
                "lat": geo_event.lat,
                "lon": geo_event.lon
            },
            "timestamp": geo_event.timestamp
        })

    return {
        "events": event_list,
        "count": len(event_list)
    }


@router.get("/health")
async def health_check():
    return {
        "status": "healthy",
        "timestamp": datetime.utcnow(),
        "service": "geofence-alert-service"
    }