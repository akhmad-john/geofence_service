import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .database import create_tables
from .services.message_service import message_service
from .api.endpoints import router
from .database import AsyncSessionLocal
from .models import GeoFence
from sqlalchemy import select

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan events"""
    # Startup
    logger.info("Starting Geofence Alert Service...")

    try:
        # Create database tables
        await create_tables()
        logger.info("Database tables created/verified")

        # Insert sample data
        await insert_sample_data()
        logger.info("Sample data inserted/verified")

        # Connect to Redis
        await message_service.connect()
        logger.info("Connected to Redis message service")

        logger.info("✅ Geofence Alert Service started successfully!")

    except Exception as e:
        logger.error(f"❌ Failed to start service: {e}")
        raise

    yield


    logger.info("Shutting down Geofence Alert Service...")

    try:
        await message_service.disconnect()
        logger.info("Disconnected from Redis")

        logger.info("✅ Service shutdown complete")

    except Exception as e:
        logger.error(f"Error during shutdown: {e}")


async def insert_sample_data():


    async with AsyncSessionLocal() as session:
        try:
            # Check if we already have geofences
            result = await session.execute(select(GeoFence))
            existing = result.first()

            if existing:
                logger.info("Sample geofences already exist, skipping insertion")
                return

            # Insert sample geofences
            sample_geofences = [
                GeoFence(
                    name="Main Farm Boundary",
                    center_lat=40.7128,
                    center_lon=-74.0060,
                    radius_km=5.0,
                    geometry_type="circle"
                ),
                GeoFence(
                    name="North Field",
                    center_lat=40.7200,
                    center_lon=-74.0100,
                    radius_km=2.0,
                    geometry_type="circle"
                ),
                GeoFence(
                    name="Equipment Yard",
                    center_lat=40.7050,
                    center_lon=-74.0000,
                    radius_km=0.5,
                    geometry_type="circle"
                ),
                GeoFence(
                    name="South Field Polygon",
                    geometry='{"type": "Polygon", "coordinates": [[[-74.0150, 40.7000], [-74.0100, 40.7000], [-74.0100, 40.7050], [-74.0150, 40.7050], [-74.0150, 40.7000]]]}',
                    geometry_type="polygon"
                )
            ]

            for geofence in sample_geofences:
                session.add(geofence)

            await session.commit()
            logger.info(f"✅ Inserted {len(sample_geofences)} sample geofences")

        except Exception as e:
            logger.error(f"Failed to insert sample data: {e}")
            await session.rollback()


# Create FastAPI app
app = FastAPI(
    title="Geofence Alert Service",
    description="A service that monitors farm equipment locations and sends alerts when devices enter/exit geofenced areas",
    version="1.0.0",
    lifespan=lifespan
)

# app.add_middleware(
#     CORSMiddleware,
#     allow_origins=["*"],
#     allow_credentials=True,
#     allow_methods=["*"],
#     allow_headers=["*"],
# )


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.error(f"Global exception on {request.url}: {exc}", exc_info=True)
    return JSONResponse(
        status_code=500,
        content={
            "error": "Internal server error",
            "detail": "An unexpected error occurred. Please check the logs."
        }
    )


# Include API routes
app.include_router(router, prefix="/api/v1", tags=["geofence"])


# Root endpoint
@app.get("/")
async def root():
    return {
        "message": "🚜 Geofence Alert Service",
        "description": "Farm equipment location monitoring and alerting system",
        "version": "1.0.0",
        "docs": "/docs",
        "health": "/api/v1/health"
    }


async def example_event_handler(event_data):
    logger.info(f"📍 GeoEvent: {event_data['device_id']} {event_data['event_type']}ed {event_data['geofence_name']}")

    if event_data['event_type'] == 'exit':
        logger.warning(f"🚨 ALERT: Device {event_data['device_id']} left authorized area!")
    elif event_data['event_type'] == 'enter':
        logger.info(f"✅ Device {event_data['device_id']} entered authorized area")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
        log_level="info"
    )