import redis
import json
from typing import List, Tuple, Optional, Dict, Any
from dataclasses import dataclass, asdict
from datetime import datetime
import logging

logger = logging.getLogger(__name__)


@dataclass
class GeoLocation:
    id: str
    latitude: float
    longitude: float
    member_type: str
    name: Optional[str] = None
    phone: Optional[str] = None
    grid_id: Optional[int] = None
    metadata: Optional[Dict[str, Any]] = None
    
    def to_dict(self) -> Dict[str, Any]:
        result = asdict(self)
        result['type'] = 'Feature'
        result['geometry'] = {
            'type': 'Point',
            'coordinates': [self.longitude, self.latitude]
        }
        return result


class GeoService:
    GEO_KEYS = {
        'volunteers': 'geo:volunteers',
        'elderly': 'geo:elderly',
        'grids': 'geo:grids',
        'groups': 'geo:groups'
    }
    
    METADATA_PREFIX = 'geo:metadata:'
    
    def __init__(self, redis_url: str = 'redis://localhost:6379/0'):
        self.redis_client = redis.from_url(redis_url, decode_responses=True)
        self._ensure_indexes()
    
    def _ensure_indexes(self):
        try:
            self.redis_client.ping()
            logger.info("GeoService: Redis connection established")
        except redis.ConnectionError as e:
            logger.warning(f"GeoService: Redis connection failed - {e}")
    
    def add_volunteer(
        self,
        volunteer_id: int,
        latitude: float,
        longitude: float,
        name: Optional[str] = None,
        phone: Optional[str] = None,
        grid_id: Optional[int] = None,
        is_leader: bool = False,
        rating: float = 5.0,
        skills: Optional[str] = None
    ) -> bool:
        return self._add_location(
            key=self.GEO_KEYS['volunteers'],
            member_id=f'volunteer:{volunteer_id}',
            latitude=latitude,
            longitude=longitude,
            metadata={
                'id': volunteer_id,
                'name': name,
                'phone': phone,
                'grid_id': grid_id,
                'is_leader': is_leader,
                'rating': rating,
                'skills': skills,
                'member_type': 'volunteer',
                'updated_at': datetime.utcnow().isoformat()
            }
        )
    
    def add_elderly(
        self,
        elderly_id: int,
        latitude: float,
        longitude: float,
        name: Optional[str] = None,
        phone: Optional[str] = None,
        grid_id: Optional[int] = None,
        is_living_alone: bool = False,
        has_difficulty: bool = False
    ) -> bool:
        return self._add_location(
            key=self.GEO_KEYS['elderly'],
            member_id=f'elderly:{elderly_id}',
            latitude=latitude,
            longitude=longitude,
            metadata={
                'id': elderly_id,
                'name': name,
                'phone': phone,
                'grid_id': grid_id,
                'is_living_alone': is_living_alone,
                'has_difficulty': has_difficulty,
                'member_type': 'elderly',
                'updated_at': datetime.utcnow().isoformat()
            }
        )
    
    def add_grid(
        self,
        grid_id: int,
        center_latitude: float,
        center_longitude: float,
        name: Optional[str] = None,
        radius_km: float = 2.0
    ) -> bool:
        return self._add_location(
            key=self.GEO_KEYS['grids'],
            member_id=f'grid:{grid_id}',
            latitude=center_latitude,
            longitude=center_longitude,
            metadata={
                'id': grid_id,
                'name': name,
                'radius_km': radius_km,
                'member_type': 'grid',
                'updated_at': datetime.utcnow().isoformat()
            }
        )
    
    def _add_location(
        self,
        key: str,
        member_id: str,
        latitude: float,
        longitude: float,
        metadata: Dict[str, Any]
    ) -> bool:
        try:
            self.redis_client.geoadd(key, (longitude, latitude, member_id))
            
            metadata_key = f"{self.METADATA_PREFIX}{member_id}"
            self.redis_client.set(metadata_key, json.dumps(metadata, ensure_ascii=False))
            
            logger.debug(f"Added location: {member_id} at ({latitude}, {longitude})")
            return True
            
        except Exception as e:
            logger.error(f"Failed to add location {member_id}: {e}")
            return False
    
    def find_nearby_volunteers(
        self,
        latitude: float,
        longitude: float,
        radius_km: float = 5.0,
        limit: int = 10,
        sort_by_distance: bool = True,
        only_leaders: bool = False
    ) -> List[Tuple[Dict[str, Any], float]]:
        members = self._find_nearby(
            key=self.GEO_KEYS['volunteers'],
            latitude=latitude,
            longitude=longitude,
            radius_km=radius_km,
            limit=limit,
            sort_by_distance=sort_by_distance
        )
        
        results = []
        for member_id, distance in members:
            metadata = self._get_metadata(member_id)
            if not metadata:
                continue
            
            if only_leaders and not metadata.get('is_leader', False):
                continue
            
            results.append((metadata, distance))
        
        return results
    
    def find_nearby_elderly(
        self,
        latitude: float,
        longitude: float,
        radius_km: float = 2.0,
        limit: int = 50
    ) -> List[Tuple[Dict[str, Any], float]]:
        members = self._find_nearby(
            key=self.GEO_KEYS['elderly'],
            latitude=latitude,
            longitude=longitude,
            radius_km=radius_km,
            limit=limit,
            sort_by_distance=True
        )
        
        results = []
        for member_id, distance in members:
            metadata = self._get_metadata(member_id)
            if metadata:
                results.append((metadata, distance))
        
        return results
    
    def find_closest_grid(
        self,
        latitude: float,
        longitude: float
    ) -> Optional[Tuple[Dict[str, Any], float]]:
        members = self._find_nearby(
            key=self.GEO_KEYS['grids'],
            latitude=latitude,
            longitude=longitude,
            radius_km=50.0,
            limit=1,
            sort_by_distance=True
        )
        
        if members:
            member_id, distance = members[0]
            metadata = self._get_metadata(member_id)
            if metadata:
                return (metadata, distance)
        
        return None
    
    def _find_nearby(
        self,
        key: str,
        latitude: float,
        longitude: float,
        radius_km: float = 5.0,
        limit: int = 100,
        sort_by_distance: bool = True
    ) -> List[Tuple[str, float]]:
        try:
            results = self.redis_client.georadius(
                key,
                longitude,
                latitude,
                radius_km,
                unit='km',
                withdist=True,
                sort='ASC' if sort_by_distance else None,
                count=limit
            )
            
            return [(member.decode() if isinstance(member, bytes) else member, distance) 
                    for member, distance in results]
            
        except Exception as e:
            logger.error(f"Failed to find nearby locations: {e}")
            return []
    
    def _get_metadata(self, member_id: str) -> Optional[Dict[str, Any]]:
        try:
            metadata_key = f"{self.METADATA_PREFIX}{member_id}"
            data = self.redis_client.get(metadata_key)
            if data:
                return json.loads(data)
        except Exception as e:
            logger.error(f"Failed to get metadata for {member_id}: {e}")
        
        return None
    
    def remove_volunteer(self, volunteer_id: int) -> bool:
        member_id = f'volunteer:{volunteer_id}'
        return self._remove_location(self.GEO_KEYS['volunteers'], member_id)
    
    def remove_elderly(self, elderly_id: int) -> bool:
        member_id = f'elderly:{elderly_id}'
        return self._remove_location(self.GEO_KEYS['elderly'], member_id)
    
    def _remove_location(self, key: str, member_id: str) -> bool:
        try:
            self.redis_client.zrem(key, member_id)
            
            metadata_key = f"{self.METADATA_PREFIX}{member_id}"
            self.redis_client.delete(metadata_key)
            
            logger.debug(f"Removed location: {member_id}")
            return True
            
        except Exception as e:
            logger.error(f"Failed to remove location {member_id}: {e}")
            return False
    
    def update_volunteer_location(
        self,
        volunteer_id: int,
        latitude: float,
        longitude: float,
        **kwargs
    ) -> bool:
        existing_metadata = self._get_metadata(f'volunteer:{volunteer_id}') or {}
        
        return self.add_volunteer(
            volunteer_id=volunteer_id,
            latitude=latitude,
            longitude=longitude,
            name=kwargs.get('name') or existing_metadata.get('name'),
            phone=kwargs.get('phone') or existing_metadata.get('phone'),
            grid_id=kwargs.get('grid_id') or existing_metadata.get('grid_id'),
            is_leader=kwargs.get('is_leader') if kwargs.get('is_leader') is not None else existing_metadata.get('is_leader', False),
            rating=kwargs.get('rating') or existing_metadata.get('rating', 5.0),
            skills=kwargs.get('skills') or existing_metadata.get('skills')
        )
    
    def get_stats(self) -> Dict[str, Any]:
        stats = {
            'volunteers_count': 0,
            'elderly_count': 0,
            'grids_count': 0
        }
        
        try:
            for key_name, redis_key in self.GEO_KEYS.items():
                count = self.redis_client.zcard(redis_key)
                stats[f'{key_name}_count'] = count
        except Exception as e:
            logger.error(f"Failed to get geo stats: {e}")
        
        return stats
    
    def rebuild_index_from_db(self, db_session) -> Dict[str, int]:
        from app.models import Volunteer, Elderly, Grid, User
        
        counts = {
            'volunteers': 0,
            'elderly': 0,
            'grids': 0
        }
        
        try:
            for key in self.GEO_KEYS.values():
                self.redis_client.delete(key)
            
            keys = self.redis_client.keys(f"{self.METADATA_PREFIX}*")
            if keys:
                self.redis_client.delete(*keys)
            
            volunteers = Volunteer.query.join(User).all()
            for volunteer in volunteers:
                user = volunteer.user
                if user.latitude and user.longitude:
                    success = self.add_volunteer(
                        volunteer_id=volunteer.id,
                        latitude=user.latitude,
                        longitude=user.longitude,
                        name=user.full_name,
                        phone=user.phone,
                        grid_id=volunteer.group_id,
                        is_leader=volunteer.is_leader,
                        rating=volunteer.rating,
                        skills=volunteer.skills
                    )
                    if success:
                        counts['volunteers'] += 1
            
            elderly_list = Elderly.query.join(User).all()
            for elderly in elderly_list:
                user = elderly.user
                if user.latitude and user.longitude:
                    success = self.add_elderly(
                        elderly_id=elderly.id,
                        latitude=user.latitude,
                        longitude=user.longitude,
                        name=user.full_name,
                        phone=user.phone,
                        grid_id=elderly.grid_id,
                        is_living_alone=elderly.is_living_alone,
                        has_difficulty=elderly.has_difficulty
                    )
                    if success:
                        counts['elderly'] += 1
            
            grids = Grid.query.all()
            for grid in grids:
                if grid.center_latitude and grid.center_longitude:
                    success = self.add_grid(
                        grid_id=grid.id,
                        center_latitude=grid.center_latitude,
                        center_longitude=grid.center_longitude,
                        name=grid.name,
                        radius_km=grid.radius_km
                    )
                    if success:
                        counts['grids'] += 1
            
            logger.info(f"GEO index rebuilt: {counts}")
            return counts
            
        except Exception as e:
            logger.error(f"Failed to rebuild GEO index: {e}")
            raise


_geo_service_instance: Optional[GeoService] = None


def get_geo_service(redis_url: str = None) -> GeoService:
    global _geo_service_instance
    
    if _geo_service_instance is None:
        from flask import current_app
        if redis_url is None:
            try:
                redis_url = current_app.config.get('REDIS_URL', 'redis://localhost:6379/0')
            except RuntimeError:
                redis_url = 'redis://localhost:6379/0'
        
        _geo_service_instance = GeoService(redis_url)
    
    return _geo_service_instance
