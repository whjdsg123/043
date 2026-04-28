import os
import tempfile
import numpy as np
from io import BytesIO
from django.conf import settings
from django.core.files.base import ContentFile
from PIL import Image as PILImage
import pydicom
from pydicom.pixel_data_handlers.util import apply_voi_lut


ALLOWED_EXTENSIONS = ['.dcm', '.dicom', '.jpg', '.jpeg', '.png', '.tif', '.tiff', '.bmp']


def get_image_format(filename):
    ext = os.path.splitext(filename)[1].lower()
    if ext in ['.dcm', '.dicom']:
        return 'dicom'
    elif ext in ['.jpg', '.jpeg']:
        return 'jpeg'
    elif ext == '.png':
        return 'png'
    elif ext in ['.tif', '.tiff']:
        return 'tiff'
    elif ext == '.bmp':
        return 'bmp'
    return None


def validate_image_file(file_obj):
    filename = file_obj.name
    ext = os.path.splitext(filename)[1].lower()
    
    if ext not in ALLOWED_EXTENSIONS:
        return False, f'不支持的文件格式: {ext}'
    
    if ext in ['.dcm', '.dicom']:
        max_size = getattr(settings, 'DICOM_MAX_SIZE', 500 * 1024 * 1024)
    else:
        max_size = getattr(settings, 'IMAGE_MAX_SIZE', 100 * 1024 * 1024)
    
    if file_obj.size > max_size:
        return False, f'文件大小超过限制: {file_obj.size} > {max_size}'
    
    return True, None


def process_dicom_file(file_obj):
    result = {
        'width': 0,
        'height': 0,
        'channels': 1,
        'metadata': {},
        'window_level': None,
        'window_width': None,
        'pixel_spacing_x': None,
        'pixel_spacing_y': None,
        'thumbnail': None,
    }
    
    try:
        with tempfile.NamedTemporaryFile(suffix='.dcm', delete=False) as tmp:
            for chunk in file_obj.chunks():
                tmp.write(chunk)
            tmp_path = tmp.name
        
        ds = pydicom.dcmread(tmp_path, force=True)
        
        result['width'] = int(ds.get('Columns', 0))
        result['height'] = int(ds.get('Rows', 0))
        
        if 'PhotometricInterpretation' in ds:
            pi = ds.PhotometricInterpretation
            if pi in ['RGB', 'PALETTE COLOR']:
                result['channels'] = 3
            elif pi == 'YBR_FULL_422':
                result['channels'] = 3
            else:
                result['channels'] = 1
        
        metadata = {}
        for elem in ds:
            if elem.tag.group not in [0xFFFE, 0x7FE0]:
                try:
                    val = elem.value
                    if isinstance(val, bytes):
                        val = val.hex()
                    elif isinstance(val, pydicom.uid.UID):
                        val = str(val)
                    metadata[elem.keyword] = val
                except Exception:
                    pass
        
        result['metadata'] = metadata
        
        if 'WindowCenter' in ds:
            wc = ds.WindowCenter
            if isinstance(wc, pydicom.multival.MultiValue):
                result['window_level'] = float(wc[0])
            else:
                result['window_level'] = float(wc)
        
        if 'WindowWidth' in ds:
            ww = ds.WindowWidth
            if isinstance(ww, pydicom.multival.MultiValue):
                result['window_width'] = float(ww[0])
            else:
                result['window_width'] = float(ww)
        
        if 'PixelSpacing' in ds:
            ps = ds.PixelSpacing
            if len(ps) >= 2:
                result['pixel_spacing_y'] = float(ps[0])
                result['pixel_spacing_x'] = float(ps[1])
        elif 'ImagerPixelSpacing' in ds:
            ips = ds.ImagerPixelSpacing
            if len(ips) >= 2:
                result['pixel_spacing_y'] = float(ips[0])
                result['pixel_spacing_x'] = float(ips[1])
        
        try:
            if 'PixelData' in ds:
                image_data = ds.pixel_array
                image_data = apply_voi_lut(image_data, ds, index=0)
                
                if image_data.dtype != np.uint8:
                    image_data = ((image_data - image_data.min()) / 
                                   (image_data.max() - image_data.min()) * 255).astype(np.uint8)
                
                pil_img = PILImage.fromarray(image_data)
                
                if pil_img.mode == 'I':
                    pil_img = pil_img.point(lambda i: i * (1 / 256)).convert('L')
                elif pil_img.mode == 'I;16':
                    pil_img = pil_img.point(lambda i: i * (1 / 256)).convert('L')
                
                max_thumb_size = (256, 256)
                pil_img.thumbnail(max_thumb_size, PILImage.Resampling.LANCZOS)
                
                thumb_io = BytesIO()
                pil_img.save(thumb_io, format='PNG')
                thumb_io.seek(0)
                
                result['thumbnail'] = ContentFile(thumb_io.getvalue(), 'thumbnail.png')
        except Exception as e:
            print(f"Error generating DICOM thumbnail: {e}")
        
        os.unlink(tmp_path)
        
    except Exception as e:
        print(f"Error processing DICOM file: {e}")
    
    return result


def process_regular_image(file_obj, format):
    result = {
        'width': 0,
        'height': 0,
        'channels': 3,
        'metadata': {},
        'window_level': None,
        'window_width': None,
        'pixel_spacing_x': None,
        'pixel_spacing_y': None,
        'thumbnail': None,
    }
    
    try:
        file_obj.seek(0)
        pil_img = PILImage.open(file_obj)
        
        result['width'] = pil_img.width
        result['height'] = pil_img.height
        
        mode = pil_img.mode
        if mode in ['L', '1']:
            result['channels'] = 1
        elif mode in ['RGB', 'YCbCr']:
            result['channels'] = 3
        elif mode in ['RGBA', 'CMYK']:
            result['channels'] = 4
        
        exif_data = {}
        try:
            exif = pil_img._getexif()
            if exif:
                for tag_id, value in exif.items():
                    tag_name = PILImage.ExifTags.TAGS.get(tag_id, str(tag_id))
                    try:
                        if isinstance(value, bytes):
                            value = value.decode('utf-8', errors='ignore')
                        exif_data[tag_name] = value
                    except Exception:
                        pass
        except Exception:
            pass
        result['metadata'] = exif_data
        
        try:
            thumb_img = pil_img.copy()
            if thumb_img.mode in ['RGBA', 'P']:
                thumb_img = thumb_img.convert('RGB')
            elif thumb_img.mode == 'I':
                thumb_img = thumb_img.point(lambda i: i * (1 / 256)).convert('L')
            elif thumb_img.mode == 'I;16':
                thumb_img = thumb_img.point(lambda i: i * (1 / 256)).convert('L')
            
            max_thumb_size = (256, 256)
            thumb_img.thumbnail(max_thumb_size, PILImage.Resampling.LANCZOS)
            
            thumb_io = BytesIO()
            thumb_img.save(thumb_io, format='PNG')
            thumb_io.seek(0)
            
            result['thumbnail'] = ContentFile(thumb_io.getvalue(), 'thumbnail.png')
        except Exception as e:
            print(f"Error generating thumbnail: {e}")
        
    except Exception as e:
        print(f"Error processing image: {e}")
    
    return result


def get_image_info(file_obj):
    filename = file_obj.name
    format = get_image_format(filename)
    
    if format == 'dicom':
        return format, process_dicom_file(file_obj)
    else:
        return format, process_regular_image(file_obj, format)
