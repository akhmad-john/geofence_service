from sqlalchemy import Column, Integer, String, Float, Boolean, DateTime, ForeignKey, Text
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import relationship
from datetime import datetime

Base = declarative_base()


class GeoFence(Base):
    __tablename__ = "geofences"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False, index=True)

    # Circle-based geofence fields
    center_lat = Column(Float, nullable=True)
    center_lon = Column(Float, nullable=True)
    radius_km = Column(Float, nullable=True)

    # Polygon-based geofence fields
    geometry = Column(Text, nullable=True)  # Store GeoJSON or WKT
    geometry_type = Column(String, default="circle")  # "circle" or "polygon"

    # Metadata
    created_at = Column(DateTime, default=datetime.utcnow)
    is_active = Column(Boolean, default=True)

    # Relationships
    device_states = relationship("DeviceState", back_populates="geofence")


class DeviceState(Base):
    __tablename__ = "device_states"

    id = Column(Integer, primary_key=True, index=True)
    device_id = Column(String, nullable=False, index=True)
    geofence_id = Column(Integer, ForeignKey("geofences.id"), nullable=False)

    # State tracking
    is_inside = Column(Boolean, nullable=False)
    last_updated = Column(DateTime, default=datetime.utcnow)
    last_lat = Column(Float, nullable=True)
    last_lon = Column(Float, nullable=True)

    # Relationships
    geofence = relationship("GeoFence", back_populates="device_states")

    # Composite index for fast lookups
    __table_args__ = (
        # Unique constraint to prevent duplicate device-geofence pairs
        {"schema": None},
    )


class GeoEvent(Base):
    __tablename__ = "geo_events"

    id = Column(Integer, primary_key=True, index=True)
    device_id = Column(String, nullable=False, index=True)
    geofence_id = Column(Integer, ForeignKey("geofences.id"))

    event_type = Column(String, nullable=False)
    lat = Column(Float, nullable=False)
    lon = Column(Float, nullable=False)
    timestamp = Column(DateTime, default=datetime.utcnow)

    geofence = relationship("GeoFence")