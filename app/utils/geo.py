import math
from typing import List, Tuple, Optional, Any


def calculate_distance(
    lat1: float, 
    lon1: float, 
    lat2: float, 
    lon2: float
) -> float:
    R = 6371.0
    
    lat1_rad = math.radians(lat1)
    lon1_rad = math.radians(lon1)
    lat2_rad = math.radians(lat2)
    lon2_rad = math.radians(lon2)
    
    dlon = lon2_rad - lon1_rad
    dlat = lat2_rad - lat1_rad
    
    a = math.sin(dlat / 2)**2 + math.cos(lat1_rad) * math.cos(lat2_rad) * math.sin(dlon / 2)**2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    
    distance = R * c
    return distance


def is_in_radius(
    target_lat: float, 
    target_lon: float, 
    center_lat: float, 
    center_lon: float, 
    radius_km: float
) -> bool:
    distance = calculate_distance(target_lat, target_lon, center_lat, center_lon)
    return distance <= radius_km


def find_closest_entity(
    target_lat: float,
    target_lon: float,
    entities: List[Any],
    get_coords: callable
) -> Tuple[Optional[Any], float]:
    closest = None
    min_distance = float('inf')
    
    for entity in entities:
        lat, lon = get_coords(entity)
        
        if lat is None or lon is None:
            continue
        
        distance = calculate_distance(target_lat, target_lon, lat, lon)
        
        if distance < min_distance:
            min_distance = distance
            closest = entity
    
    return closest, min_distance


def find_entities_in_radius(
    target_lat: float,
    target_lon: float,
    entities: List[Any],
    get_coords: callable,
    radius_km: float
) -> List[Tuple[Any, float]]:
    entities_in_radius = []
    
    for entity in entities:
        lat, lon = get_coords(entity)
        
        if lat is None or lon is None:
            continue
        
        distance = calculate_distance(target_lat, target_lon, lat, lon)
        
        if distance <= radius_km:
            entities_in_radius.append((entity, distance))
    
    entities_in_radius.sort(key=lambda x: x[1])
    return entities_in_radius


def haversine_formula(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    return calculate_distance(lat1, lon1, lat2, lon2)


def get_bounding_box(
    center_lat: float,
    center_lon: float,
    radius_km: float
) -> Tuple[float, float, float, float]:
    lat_offset = radius_km / 111.0
    lon_offset = radius_km / (111.0 * math.cos(math.radians(center_lat)))
    
    min_lat = center_lat - lat_offset
    max_lat = center_lat + lat_offset
    min_lon = center_lon - lon_offset
    max_lon = center_lon + lon_offset
    
    return min_lat, max_lat, min_lon, max_lon
