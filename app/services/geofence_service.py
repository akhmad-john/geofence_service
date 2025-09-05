import json
import logging
from typing import List, Optional, Tuple
from datetime import datetime
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update

from shapely.geometry import Point, Polygon
from geopy.distance import geodesic

from ..models import GeoFence, DeviceState, GeoEvent
from ..schemas import GeoFenceResult, GeoEventMessage
from .message_service import MessageService

logger = logging.getLogger(__name__)


class GeoFenceService:
    def __init__(self, db_session: AsyncSession, message_service: MessageService):
        self.db = db_session
        self.message_service = message_service

    async def check_device_location(
            self,
            device_id: str,
            lat: float,
            lon: float
    ) -> Tuple[List[GeoFenceResult], int]:
        logger.info(f"Checking location for device {device_id} at ({lat}, {lon})")

        geofences = await self._get_active_geofences()

        results = []
        alerts_sent = 0

        for geofence in geofences:
            is_inside, distance_km = await self._is_inside_geofence(lat, lon, geofence)

            previous_state = await self._get_device_state(device_id, geofence.id)

            state_changed = False

            if previous_state is None:
                await self._create_device_state(device_id, geofence.id, is_inside, lat, lon)


                if not is_inside:
                    await self._send_geo_alert(device_id, geofence, "exit", lat, lon)
                    alerts_sent += 1
                    state_changed = True

            elif previous_state.is_inside != is_inside:
                await self._update_device_state(device_id, geofence.id, is_inside, lat, lon)

                event_type = "enter" if is_inside else "exit"
                await self._send_geo_alert(device_id, geofence, event_type, lat, lon)
                alerts_sent += 1
                state_changed = True

                logger.info(f"Device {device_id} {event_type}ed geofence '{geofence.name}'")
            else:
                await self._update_device_location(device_id, geofence.id, lat, lon)

            result = GeoFenceResult(
                geofence_id=geofence.id,
                geofence_name=geofence.name,
                is_inside=is_inside,
                state_changed=state_changed,
                distance_km=distance_km
            )
            results.append(result)

        logger.info(f"Location check complete. {alerts_sent} alerts sent.")
        return results, alerts_sent

    async def _get_active_geofences(self) -> List[GeoFence]:
        query = select(GeoFence).where(GeoFence.is_active == True)
        result = await self.db.execute(query)
        return result.scalars().all()

    async def _is_inside_geofence(
            self,
            lat: float,
            lon: float,
            geofence: GeoFence
    ) -> Tuple[bool, Optional[float]]:
        if geofence.geometry_type == "circle":
            return await self._is_inside_circle(lat, lon, geofence)
        elif geofence.geometry_type == "polygon":
            return await self._is_inside_polygon(lat, lon, geofence)
        else:
            logger.error(f"Unknown geometry type: {geofence.geometry_type}")
            return False, None

    async def _is_inside_circle(
            self,
            lat: float,
            lon: float,
            geofence: GeoFence
    ) -> Tuple[bool, float]:
        distance_km = geodesic(
            (lat, lon),
            (geofence.center_lat, geofence.center_lon)
        ).km

        is_inside = distance_km <= geofence.radius_km
        return is_inside, distance_km

    async def _is_inside_polygon(
            self,
            lat: float,
            lon: float,
            geofence: GeoFence
    ) -> Tuple[bool, Optional[float]]:
        try:
            geometry_data = json.loads(geofence.geometry)

            if geometry_data.get("type") == "Polygon":
                coordinates = geometry_data["coordinates"][0]
            elif "coordinates" in geometry_data:
                coordinates = geometry_data["coordinates"]
            else:
                coordinates = geometry_data  # Assume it's just coordinate array

            polygon_coords = [(coord[0], coord[1]) for coord in coordinates]
            polygon = Polygon(polygon_coords)

            point = Point(lon, lat)  # uses (lon, lat)
            is_inside = polygon.contains(point)

            # Calculate distance to polygon center for reference
            centroid = polygon.centroid
            distance_km = geodesic((lat, lon), (centroid.y, centroid.x)).km

            return is_inside, distance_km

        except (json.JSONDecodeError, KeyError, IndexError) as e:
            logger.error(f"Error parsing polygon geometry: {e}")
            return False, None

    async def _get_device_state(
            self,
            device_id: str,
            geofence_id: int
    ) -> Optional[DeviceState]:
        query = select(DeviceState).where(
            DeviceState.device_id == device_id,
            DeviceState.geofence_id == geofence_id
        )
        result = await self.db.execute(query)
        return result.scalar_one_or_none()

    async def _create_device_state(
            self,
            device_id: str,
            geofence_id: int,
            is_inside: bool,
            lat: float,
            lon: float
    ):
        device_state = DeviceState(
            device_id=device_id,
            geofence_id=geofence_id,
            is_inside=is_inside,
            last_lat=lat,
            last_lon=lon,
            last_updated=datetime.utcnow()
        )
        self.db.add(device_state)
        await self.db.commit()

    async def _update_device_state(
            self,
            device_id: str,
            geofence_id: int,
            is_inside: bool,
            lat: float,
            lon: float
    ):
        query = (
            update(DeviceState)
            .where(
                DeviceState.device_id == device_id,
                DeviceState.geofence_id == geofence_id
            )
            .values(
                is_inside=is_inside,
                last_lat=lat,
                last_lon=lon,
                last_updated=datetime.utcnow()
            )
        )
        await self.db.execute(query)
        await self.db.commit()

    async def _update_device_location(
            self,
            device_id: str,
            geofence_id: int,
            lat: float,
            lon: float
    ):
        """Update device location without changing state"""
        query = (
            update(DeviceState)
            .where(
                DeviceState.device_id == device_id,
                DeviceState.geofence_id == geofence_id
            )
            .values(
                last_lat=lat,
                last_lon=lon,
                last_updated=datetime.utcnow()
            )
        )
        await self.db.execute(query)
        await self.db.commit()

    async def _send_geo_alert(
            self,
            device_id: str,
            geofence: GeoFence,
            event_type: str,
            lat: float,
            lon: float
    ):
        # Create event message
        event = GeoEventMessage(
            device_id=device_id,
            geofence_id=geofence.id,
            geofence_name=geofence.name,
            event_type=event_type,
            lat=lat,
            lon=lon,
            timestamp=datetime.utcnow()
        )

        # Send to Redis
        await self.message_service.publish_geo_event(event)

        geo_event = GeoEvent(
            device_id=device_id,
            geofence_id=geofence.id,
            event_type=event_type,
            lat=lat,
            lon=lon,
            timestamp=datetime.utcnow()
        )
        self.db.add(geo_event)
