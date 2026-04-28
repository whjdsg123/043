import os
import hashlib
import json
import base64
import logging
from datetime import datetime, timedelta
from functools import wraps
from pathlib import Path
from threading import Lock
from typing import Optional, Tuple, Dict, Any
from django.conf import settings
from django.utils import timezone

import numpy as np
import cv2

logger = logging.getLogger(__name__)


class TileCache:
    TILE_SIZE = 256
    OVERLAP = 16
    
    def __init__(self, cache_dir=None):
        self.cache_dir = cache_dir or os.path.join(settings.MEDIA_ROOT, 'tile_cache')
        self.memory_cache: Dict[str, Any] = {}
        self.memory_cache_lock = Lock()
        self.max_memory_items = 1000
        
        os.makedirs(self.cache_dir, exist_ok=True)
    
    def _get_cache_key(self, image_id: str, level: int, x: int, y: int, 
                        window_level: float = None, window_width: float = None) -> str:
        key_parts = [str(image_id), str(level), str(x), str(y)]
        
        if window_level is not None and window_width is not None:
            key_parts.extend([f"wl{window_level:.1f}", f"ww{window_width:.1f}"])
        
        key_str = "_".join(key_parts)
        return hashlib.md5(key_str.encode()).hexdigest()
    
    def _get_cache_path(self, cache_key: str) -> str:
        subdir = cache_key[:2]
        dir_path = os.path.join(self.cache_dir, subdir)
        os.makedirs(dir_path, exist_ok=True)
        return os.path.join(dir_path, f"{cache_key}.png")
    
    def _get_info_path(self, cache_key: str) -> str:
        subdir = cache_key[:2]
        return os.path.join(self.cache_dir, subdir, f"{cache_key}.json")
    
    def get_from_memory(self, cache_key: str) -> Optional[np.ndarray]:
        with self.memory_cache_lock:
            if cache_key in self.memory_cache:
                entry = self.memory_cache[cache_key]
                if timezone.now() - entry['timestamp'] < timedelta(minutes=5):
                    entry['timestamp'] = timezone.now()
                    return entry['data']
                else:
                    del self.memory_cache[cache_key]
        return None
    
    def set_to_memory(self, cache_key: str, data: np.ndarray):
        with self.memory_cache_lock:
            if len(self.memory_cache) >= self.max_memory_items:
                oldest_key = next(iter(self.memory_cache))
                del self.memory_cache[oldest_key]
            
            self.memory_cache[cache_key] = {
                'data': data.copy() if isinstance(data, np.ndarray) else data,
                'timestamp': timezone.now()
            }
    
    def get_from_disk(self, cache_key: str) -> Optional[np.ndarray]:
        cache_path = self._get_cache_path(cache_key)
        info_path = self._get_info_path(cache_key)
        
        if not os.path.exists(cache_path):
            return None
        
        try:
            if os.path.exists(info_path):
                with open(info_path, 'r') as f:
                    info = json.load(f)
                    created_at = datetime.fromisoformat(info.get('created_at', ''))
                    if timezone.now().replace(tzinfo=None) - created_at > timedelta(days=7):
                        os.remove(cache_path)
                        os.remove(info_path)
                        return None
            
            img = cv2.imread(cache_path, cv2.IMREAD_UNCHANGED)
            return img
            
        except Exception as e:
            logger.warning(f"Failed to read cache {cache_key}: {e}")
            return None
    
    def set_to_disk(self, cache_key: str, data: np.ndarray, info: dict = None):
        try:
            cache_path = self._get_cache_path(cache_key)
            info_path = self._get_info_path(cache_key)
            
            cv2.imwrite(cache_path, data, [cv2.IMWRITE_PNG_COMPRESSION, 6])
            
            if info is None:
                info = {}
            info['created_at'] = timezone.now().isoformat()
            info['shape'] = list(data.shape) if hasattr(data, 'shape') else None
            
            with open(info_path, 'w') as f:
                json.dump(info, f)
                
        except Exception as e:
            logger.error(f"Failed to write cache {cache_key}: {e}")
    
    def get(self, image_id: str, level: int, x: int, y: int,
            window_level: float = None, window_width: float = None) -> Optional[np.ndarray]:
        cache_key = self._get_cache_key(image_id, level, x, y, window_level, window_width)
        
        result = self.get_from_memory(cache_key)
        if result is not None:
            return result
        
        result = self.get_from_disk(cache_key)
        if result is not None:
            self.set_to_memory(cache_key, result)
            return result
        
        return None
    
    def set(self, image_id: str, level: int, x: int, y: int, data: np.ndarray,
            window_level: float = None, window_width: float = None, info: dict = None):
        cache_key = self._get_cache_key(image_id, level, x, y, window_level, window_width)
        self.set_to_memory(cache_key, data)
        self.set_to_disk(cache_key, data, info)
    
    def clear(self, image_id: str = None):
        if image_id is None:
            with self.memory_cache_lock:
                self.memory_cache.clear()
            import shutil
            shutil.rmtree(self.cache_dir, ignore_errors=True)
            os.makedirs(self.cache_dir, exist_ok=True)
        else:
            with self.memory_cache_lock:
                keys_to_delete = [k for k in self.memory_cache if str(image_id) in k]
                for k in keys_to_delete:
                    del self.memory_cache[k]
            
            for root, dirs, files in os.walk(self.cache_dir):
                for file in files:
                    if str(image_id) in file:
                        try:
                            os.remove(os.path.join(root, file))
                        except Exception:
                            pass


tile_cache = TileCache()


def memory_cache(ttl_minutes=5):
    def decorator(func):
        _cache = {}
        _lock = Lock()
        
        @wraps(func)
        def wrapper(*args, **kwargs):
            cache_key = hashlib.md5(
                str((args, tuple(sorted(kwargs.items())))).encode()
            ).hexdigest()
            
            with _lock:
                if cache_key in _cache:
                    entry = _cache[cache_key]
                    if timezone.now() - entry['timestamp'] < timedelta(minutes=ttl_minutes):
                        return entry['data']
                    else:
                        del _cache[cache_key]
            
            result = func(*args, **kwargs)
            
            with _lock:
                if len(_cache) > 1000:
                    oldest_key = next(iter(_cache))
                    del _cache[oldest_key]
                _cache[cache_key] = {
                    'data': result,
                    'timestamp': timezone.now()
                }
            
            return result
        
        return wrapper
    return decorator


class ImagePyramid:
    TILE_SIZE = 256
    
    def __init__(self, image_array: np.ndarray):
        self.original = image_array
        self.levels = self._build_pyramid()
    
    def _build_pyramid(self) -> list:
        pyramid = [self.original.copy()]
        current = self.original.copy()
        
        min_size = self.TILE_SIZE // 2
        
        while True:
            next_level = self._downsample(current)
            if next_level.shape[0] < min_size or next_level.shape[1] < min_size:
                break
            pyramid.append(next_level)
            current = next_level
        
        return pyramid
    
    def _downsample(self, img: np.ndarray) -> np.ndarray:
        new_height = (img.shape[0] + 1) // 2
        new_width = (img.shape[1] + 1) // 2
        
        if len(img.shape) == 3:
            return cv2.resize(img, (new_width, new_height), interpolation=cv2.INTER_AREA)
        else:
            return cv2.resize(img, (new_width, new_height), interpolation=cv2.INTER_AREA)
    
    def get_level(self, level: int) -> np.ndarray:
        if level < 0 or level >= len(self.levels):
            raise IndexError(f"Level {level} out of range. Available levels: 0-{len(self.levels)-1}")
        return self.levels[level]
    
    def get_num_levels(self) -> int:
        return len(self.levels)
    
    def get_tile(self, level: int, x: int, y: int, overlap: int = 0) -> np.ndarray:
        if level >= len(self.levels):
            return None
        
        img = self.levels[level]
        tile_size = self.TILE_SIZE
        
        start_x = x * tile_size
        start_y = y * tile_size
        
        if start_x >= img.shape[1] or start_y >= img.shape[0]:
            return None
        
        if overlap > 0:
            start_x = max(0, start_x - overlap)
            start_y = max(0, start_y - overlap)
            end_x = min(img.shape[1], (x + 1) * tile_size + overlap)
            end_y = min(img.shape[0], (y + 1) * tile_size + overlap)
        else:
            end_x = min(img.shape[1], (x + 1) * tile_size)
            end_y = min(img.shape[0], (y + 1) * tile_size)
        
        tile = img[start_y:end_y, start_x:end_x].copy()
        
        if len(tile.shape) == 2:
            target_height = tile_size + 2 * overlap if overlap else tile_size
            target_width = tile_size + 2 * overlap if overlap else tile_size
            
            if tile.shape[0] < target_height or tile.shape[1] < target_width:
                padded = np.zeros((target_height, target_width), dtype=tile.dtype)
                padded[:tile.shape[0], :tile.shape[1]] = tile
                tile = padded
        else:
            target_height = tile_size + 2 * overlap if overlap else tile_size
            target_width = tile_size + 2 * overlap if overlap else tile_size
            
            if tile.shape[0] < target_height or tile.shape[1] < target_width:
                padded = np.zeros((target_height, target_width, tile.shape[2]), dtype=tile.dtype)
                padded[:tile.shape[0], :tile.shape[1]] = tile
                tile = padded
        
        return tile
    
    def get_tile_count(self, level: int) -> Tuple[int, int]:
        if level >= len(self.levels):
            return 0, 0
        
        img = self.levels[level]
        num_x = (img.shape[1] + self.TILE_SIZE - 1) // self.TILE_SIZE
        num_y = (img.shape[0] + self.TILE_SIZE - 1) // self.TILE_SIZE
        
        return num_x, num_y


class LargeImageRenderer:
    TILE_SIZE = 256
    
    def __init__(self, cache: TileCache = None):
        self.cache = cache or tile_cache
    
    def _calculate_num_levels(self, width: int, height: int) -> int:
        max_dim = max(width, height)
        levels = 0
        while max_dim >= self.TILE_SIZE:
            max_dim = max_dim // 2
            levels += 1
        return levels + 1
    
    def get_viewport_tiles(self, image_data: np.ndarray, image_id: str,
                            viewport_x: float, viewport_y: float,
                            viewport_width: int, viewport_height: int,
                            zoom: float = 1.0,
                            window_level: float = None, window_width: float = None):
        original_height, original_width = image_data.shape[:2]
        
        num_levels = self._calculate_num_levels(original_width, original_height)
        target_level = min(num_levels - 1, max(0, int(np.log2(1.0 / zoom))))
        
        scale_factor = 1.0 / (2 ** target_level)
        
        scaled_width = int(original_width * scale_factor)
        scaled_height = int(original_height * scale_factor)
        
        start_x = int(max(0, viewport_x))
        start_y = int(max(0, viewport_y))
        end_x = min(scaled_width, start_x + viewport_width)
        end_y = min(scaled_height, start_y + viewport_height)
        
        tile_start_x = start_x // self.TILE_SIZE
        tile_start_y = start_y // self.TILE_SIZE
        tile_end_x = (end_x + self.TILE_SIZE - 1) // self.TILE_SIZE
        tile_end_y = (end_y + self.TILE_SIZE - 1) // self.TILE_SIZE
        
        pyramid = ImagePyramid(image_data)
        
        tiles = []
        for y in range(tile_start_y, tile_end_y):
            for x in range(tile_start_x, tile_end_x):
                cached = self.cache.get(
                    image_id, target_level, x, y,
                    window_level, window_width
                )
                
                if cached is not None:
                    tile_data = cached
                else:
                    tile_data = pyramid.get_tile(target_level, x, y)
                    
                    if tile_data is not None and window_level is not None and window_width is not None:
                        tile_data = self._apply_window_level(tile_data, window_level, window_width)
                    
                    if tile_data is not None:
                        self.cache.set(
                            image_id, target_level, x, y, tile_data,
                            window_level, window_width
                        )
                
                if tile_data is not None:
                    tiles.append({
                        'x': x,
                        'y': y,
                        'level': target_level,
                        'tile_x': x * self.TILE_SIZE,
                        'tile_y': y * self.TILE_SIZE,
                        'scale': scale_factor,
                        'tile_size': self.TILE_SIZE,
                        'data': tile_data,
                    })
        
        return {
            'tiles': tiles,
            'viewport': {
                'start_x': start_x,
                'start_y': start_y,
                'width': viewport_width,
                'height': viewport_height,
            },
            'level': target_level,
            'scale': scale_factor,
            'original_size': {'width': original_width, 'height': original_height},
        }
    
    def _apply_window_level(self, img: np.ndarray, window_level: float, window_width: float) -> np.ndarray:
        if img.dtype == np.uint8:
            return img
        
        min_val = window_level - window_width / 2
        max_val = window_level + window_width / 2
        
        scaled = np.clip((img.astype(np.float32) - min_val) / (max_val - min_val) * 255, 0, 255)
        return scaled.astype(np.uint8)
    
    def get_tile(self, image_data: np.ndarray, image_id: str,
                  level: int, x: int, y: int,
                  window_level: float = None, window_width: float = None) -> Tuple[np.ndarray, dict]:
        cached = self.cache.get(image_id, level, x, y, window_level, window_width)
        
        if cached is not None:
            info = {
                'level': level,
                'x': x,
                'y': y,
                'tile_size': self.TILE_SIZE,
                'from_cache': True,
            }
            return cached, info
        
        pyramid = ImagePyramid(image_data)
        tile_data = pyramid.get_tile(level, x, y)
        
        if tile_data is None:
            return None, None
        
        if window_level is not None and window_width is not None:
            tile_data = self._apply_window_level(tile_data, window_level, window_width)
        
        self.cache.set(image_id, level, x, y, tile_data, window_level, window_width)
        
        info = {
            'level': level,
            'x': x,
            'y': y,
            'tile_size': self.TILE_SIZE,
            'from_cache': False,
        }
        
        return tile_data, info
    
    def generate_all_tiles(self, image_data: np.ndarray, image_id: str,
                           window_level: float = None, window_width: float = None,
                           progress_callback=None):
        pyramid = ImagePyramid(image_data)
        num_levels = pyramid.get_num_levels()
        
        total_tiles = 0
        for level in range(num_levels):
            num_x, num_y = pyramid.get_tile_count(level)
            total_tiles += num_x * num_y
        
        generated = 0
        for level in range(num_levels):
            num_x, num_y = pyramid.get_tile_count(level)
            
            for y in range(num_y):
                for x in range(num_x):
                    tile_data = pyramid.get_tile(level, x, y)
                    
                    if tile_data is not None:
                        if window_level is not None and window_width is not None:
                            tile_data = self._apply_window_level(tile_data, window_level, window_width)
                        
                        self.cache.set(image_id, level, x, y, tile_data, window_level, window_width)
                    
                    generated += 1
                    if progress_callback:
                        progress_callback(generated, total_tiles)
        
        return {
            'num_levels': num_levels,
            'total_tiles': total_tiles,
        }


large_image_renderer = LargeImageRenderer()
