from pydantic import BaseModel, validator
from typing import Optional, List, Any, Dict
from datetime import datetime


# Request/Response Models

class LocationCheckRequest(BaseModel):
    device_id: str
    lat: float
    lon: float

    @validator('lat')
    def validate_latitude(cls, v):
        if not -90 <= v <= 90:
            raise ValueError('Latitude must be between -90 and 90')
        return v

    @validator('lon')
    def validate_longitude(cls, v):
        if not -180 <= v <= 180:
            raise ValueError('Longitude must be between -180 and 180')
        return v


class GeoFenceResult(BaseModel):
    geofence_id: int
    geofence_name: str
    is_inside: bool
    state_changed: bool
    distance_km: Optional[float] = None


class LocationCheckResponse(BaseModel):
    device_id: str
    timestamp: datetime
    lat: float
    lon: float
    geofence_results: List[GeoFenceResult]
    alerts_sent: int

    class Config:
        from_attributes = True



class GeoFenceCreate(BaseModel):
    name: str
    geometry_type: str = "circle"  # "circle" or "polygon"

    # Circle fields
    center_lat: Optional[float] = None
    center_lon: Optional[float] = None
    radius_km: Optional[float] = None

    # Polygon fields
    geometry: Optional[str] = None  # GeoJSON string

    @validator('geometry_type')
    def validate_geometry_type(cls, v):
        if v not in ['circle', 'polygon']:
            raise ValueError('geometry_type must be "circle" or "polygon"')
        return v

    def validate_circle_fields(self):
        if self.geometry_type == 'circle':
            if not all([self.center_lat is not None, self.center_lon is not None, self.radius_km is not None]):
                raise ValueError('Circle geofences require center_lat, center_lon, and radius_km')

    def validate_polygon_fields(self):
        if self.geometry_type == 'polygon':
            if not self.geometry:
                raise ValueError('Polygon geofences require geometry (GeoJSON)')


class GeoFenceResponse(BaseModel):
    id: int
    name: str
    geometry_type: str
    center_lat: Optional[float]
    center_lon: Optional[float]
    radius_km: Optional[float]
    geometry: Optional[str]
    is_active: bool
    created_at: datetime

    class Config:
        from_attributes = True


# Event Models

class GeoEventMessage(BaseModel):
    """Message format for Redis pub/sub"""
    device_id: str
    geofence_id: int
    geofence_name: str
    event_type: str  # "enter" or "exit"
    lat: float
    lon: float
    timestamp: datetime

    class Config:
        json_encoders = {
            datetime: lambda v: v.isoformat()
        }