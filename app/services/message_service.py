import os
import json
import logging
from typing import Optional
import redis.asyncio as redis
from ..schemas import GeoEventMessage

logger = logging.getLogger(__name__)


class MessageService:
    def __init__(self):
        self.redis_url = os.getenv("REDIS_URL", "redis://localhost:6379")
        self.redis_client: Optional[redis.Redis] = None
        self.geo_events_channel = "geo-events"

    async def connect(self):
        """Initialize Redis connection"""
        try:
            self.redis_client = redis.from_url(
                self.redis_url,
                encoding="utf-8",
                decode_responses=True
            )
            # Test connection
            await self.redis_client.ping()
            logger.info(f"Connected to Redis at {self.redis_url}")
        except Exception as e:
            logger.error(f"Failed to connect to Redis: {e}")
            raise

    async def disconnect(self):
        if self.redis_client:
            await self.redis_client.close()
            logger.info("Disconnected from Redis")

    async def publish_geo_event(self, event: GeoEventMessage):
        if not self.redis_client:
            logger.error("Redis client not connected")
            return

        try:
            message = event.model_dump_json()

            # Publish to channel
            await self.redis_client.publish(self.geo_events_channel, message)

            logger.info(
                f"Published {event.event_type} event for device {event.device_id} "
                f"in geofence '{event.geofence_name}'"
            )

        except Exception as e:
            logger.error(f"Failed to publish geo event: {e}")

    async def subscribe_to_geo_events(self, callback_func):
        if not self.redis_client:
            logger.error("Redis client not connected")
            return

        try:
            pubsub = self.redis_client.pubsub()
            await pubsub.subscribe(self.geo_events_channel)

            logger.info(f"Subscribed to {self.geo_events_channel}")

            async for message in pubsub.listen():
                if message["type"] == "message":
                    try:
                        # Parse JSON message
                        event_data = json.loads(message["data"])

                        # Call the callback function
                        await callback_func(event_data)

                    except json.JSONDecodeError as e:
                        logger.error(f"Failed to parse message: {e}")
                    except Exception as e:
                        logger.error(f"Callback function failed: {e}")

        except Exception as e:
            logger.error(f"Subscription failed: {e}")

    async def get_recent_events(self, limit: int = 100) -> list:
        if not self.redis_client:
            return []

        try:
            events_key = "recent_geo_events"
            events = await self.redis_client.lrange(events_key, 0, limit - 1)

            # Parse JSON events
            parsed_events = []
            for event_json in events:
                try:
                    parsed_events.append(json.loads(event_json))
                except json.JSONDecodeError:
                    continue

            return parsed_events

        except Exception as e:
            logger.error(f"Failed to get recent events: {e}")
            return []

    async def store_event_in_cache(self, event: GeoEventMessage, ttl_seconds: int = 86400):
        if not self.redis_client:
            return

        try:
            events_key = "recent_geo_events"
            event_json = event.model_dump_json()

            # Add to list (LPUSH adds to the beginning)
            await self.redis_client.lpush(events_key, event_json)

            # Keep only last 1000 events
            await self.redis_client.ltrim(events_key, 0, 999)

            # Set TTL on the list
            await self.redis_client.expire(events_key, ttl_seconds)

        except Exception as e:
            logger.error(f"Failed to store event in cache: {e}")


message_service = MessageService()