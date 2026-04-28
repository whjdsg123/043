import os
import tempfile
import numpy as np
from io import BytesIO
from PIL import Image as PILImage
import pydicom
from pydicom.pixel_data_handlers.util import apply_voi_lut, apply_modality_lut
from pydicom.uid import ImplicitVRLittleEndian, ExplicitVRLittleEndian
from django.conf import settings


class DicomProcessor:
    def __init__(self, dicom_path=None, dicom_file=None):
        self.dataset = None
        self.pixel_array = None
        self.window_levels = []
        self.window_widths = []
        self.current_window_level = None
        self.current_window_width = None
        
        if dicom_path:
            self.load_from_path(dicom_path)
        elif dicom_file:
            self.load_from_file(dicom_file)

    def load_from_path(self, dicom_path):
        self.dataset = pydicom.dcmread(dicom_path, force=True)
        self._process_pixel_data()
        self._extract_window_settings()
        return self

    def load_from_file(self, dicom_file):
        with tempfile.NamedTemporaryFile(suffix='.dcm', delete=False) as tmp:
            if hasattr(dicom_file, 'chunks'):
                for chunk in dicom_file.chunks():
                    tmp.write(chunk)
            else:
                tmp.write(dicom_file.read())
            tmp_path = tmp.name
        
        try:
            self.dataset = pydicom.dcmread(tmp_path, force=True)
            self._process_pixel_data()
            self._extract_window_settings()
        finally:
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)
        
        return self

    def _process_pixel_data(self):
        if 'PixelData' not in self.dataset:
            self.pixel_array = None
            return
        
        try:
            self.pixel_array = self.dataset.pixel_array
        except Exception as e:
            print(f"Error reading pixel data: {e}")
            self.pixel_array = None

    def _extract_window_settings(self):
        self.window_levels = []
        self.window_widths = []
        
        if 'WindowCenter' in self.dataset:
            wc = self.dataset.WindowCenter
            if isinstance(wc, pydicom.multival.MultiValue):
                self.window_levels = [float(v) for v in wc]
            else:
                self.window_levels = [float(wc)]
        
        if 'WindowWidth' in self.dataset:
            ww = self.dataset.WindowWidth
            if isinstance(ww, pydicom.multival.MultiValue):
                self.window_widths = [float(v) for v in ww]
            else:
                self.window_widths = [float(ww)]
        
        if self.pixel_array is not None and len(self.window_levels) == 0:
            min_val = float(self.pixel_array.min())
            max_val = float(self.pixel_array.max())
            self.window_levels = [(max_val + min_val) / 2.0]
            self.window_widths = [max_val - min_val]
        
        if self.window_levels:
            self.current_window_level = self.window_levels[0]
        if self.window_widths:
            self.current_window_width = self.window_widths[0]

    def get_metadata(self):
        if not self.dataset:
            return {}
        
        metadata = {}
        
        important_tags = [
            'PatientName', 'PatientID', 'PatientBirthDate', 'PatientSex',
            'StudyInstanceUID', 'StudyDate', 'StudyTime', 'StudyDescription',
            'SeriesInstanceUID', 'SeriesNumber', 'SeriesDescription', 'Modality',
            'SOPInstanceUID', 'SOPClassUID', 'InstanceNumber',
            'BodyPartExamined', 'ViewPosition', 'Laterality',
            'Rows', 'Columns', 'PhotometricInterpretation',
            'BitsAllocated', 'BitsStored', 'HighBit', 'PixelRepresentation',
            'WindowCenter', 'WindowWidth', 'WindowCenterWidthExplanation',
            'RescaleIntercept', 'RescaleSlope', 'RescaleType',
            'PixelSpacing', 'ImagerPixelSpacing', 'SpacingBetweenSlices',
            'SliceThickness', 'SliceLocation',
            'ImagePositionPatient', 'ImageOrientationPatient',
            'AcquisitionDate', 'AcquisitionTime',
            'ContentDate', 'ContentTime',
            'Manufacturer', 'ManufacturerModelName', 'SoftwareVersions',
            'InstitutionName', 'StationName',
        ]
        
        for tag in important_tags:
            if hasattr(self.dataset, tag):
                try:
                    val = getattr(self.dataset, tag)
                    if isinstance(val, pydicom.uid.UID):
                        metadata[tag] = str(val)
                    elif isinstance(val, pydicom.multival.MultiValue):
                        metadata[tag] = [str(v) for v in val]
                    elif isinstance(val, bytes):
                        try:
                            metadata[tag] = val.decode('utf-8')
                        except:
                            metadata[tag] = val.hex()
                    elif hasattr(val, '__str__'):
                        metadata[tag] = str(val)
                    else:
                        metadata[tag] = val
                except Exception as e:
                    metadata[tag] = f'Error: {str(e)}'
        
        if self.pixel_array is not None:
            metadata['_PixelArray'] = {
                'shape': self.pixel_array.shape,
                'dtype': str(self.pixel_array.dtype),
                'min': float(self.pixel_array.min()),
                'max': float(self.pixel_array.max()),
            }
        
        return metadata

    def get_window_settings(self):
        return {
            'available_window_levels': self.window_levels,
            'available_window_widths': self.window_widths,
            'current_window_level': self.current_window_level,
            'current_window_width': self.current_window_width,
        }

    def apply_window_level(self, window_level=None, window_width=None):
        if self.pixel_array is None:
            return None
        
        if window_level is not None:
            self.current_window_level = window_level
        if window_width is not None:
            self.current_window_width = window_width
        
        if self.current_window_level is None or self.current_window_width is None:
            return None
        
        img_data = self.pixel_array.copy()
        
        if 'RescaleIntercept' in self.dataset and 'RescaleSlope' in self.dataset:
            try:
                intercept = float(self.dataset.RescaleIntercept)
                slope = float(self.dataset.RescaleSlope)
                img_data = img_data * slope + intercept
            except Exception:
                pass
        
        wl = self.current_window_level
        ww = self.current_window_width
        
        min_val = wl - ww / 2.0
        max_val = wl + ww / 2.0
        
        img_data = np.clip(img_data, min_val, max_val)
        img_data = ((img_data - min_val) / (max_val - min_val) * 255.0)
        img_data = img_data.astype(np.uint8)
        
        return img_data

    def apply_voi_lut_from_dataset(self):
        if self.pixel_array is None:
            return None
        
        try:
            img_data = apply_voi_lut(self.pixel_array, self.dataset)
            return img_data
        except Exception as e:
            print(f"Error applying VOI LUT: {e}")
            return None

    def to_image(self, window_level=None, window_width=None, as_8bit=True):
        img_data = self.apply_window_level(window_level, window_width)
        
        if img_data is None:
            if self.pixel_array is None:
                return None
            img_data = self.pixel_array
        
        if len(img_data.shape) == 3:
            if img_data.shape[0] == 3 or img_data.shape[0] == 4:
                img_data = np.transpose(img_data, (1, 2, 0))
            elif img_data.shape[2] == 3 or img_data.shape[2] == 4:
                pass
            else:
                img_data = img_data[:, :, 0] if img_data.shape[2] > 1 else img_data
        
        pil_img = PILImage.fromarray(img_data)
        
        if pil_img.mode == 'I':
            pil_img = pil_img.point(lambda i: i * (1 / 256)).convert('L')
        elif pil_img.mode == 'I;16':
            pil_img = pil_img.point(lambda i: i * (1 / 256)).convert('L')
        elif pil_img.mode == 'F':
            pil_img = pil_img.point(lambda i: i * (1 / 256)).convert('L')
        
        return pil_img

    def to_png_bytes(self, window_level=None, window_width=None):
        pil_img = self.to_image(window_level, window_width)
        if pil_img is None:
            return None
        
        if pil_img.mode in ['RGBA', 'P']:
            pil_img = pil_img.convert('RGB')
        
        png_io = BytesIO()
        pil_img.save(png_io, format='PNG')
        png_io.seek(0)
        return png_io.getvalue()

    def to_jpeg_bytes(self, window_level=None, window_width=None, quality=90):
        pil_img = self.to_image(window_level, window_width)
        if pil_img is None:
            return None
        
        if pil_img.mode in ['RGBA', 'P', 'L']:
            pil_img = pil_img.convert('RGB')
        
        jpeg_io = BytesIO()
        pil_img.save(jpeg_io, format='JPEG', quality=quality)
        jpeg_io.seek(0)
        return jpeg_io.getvalue()

    def get_histogram(self, bins=256):
        if self.pixel_array is None:
            return None
        
        data = self.pixel_array.flatten()
        
        min_val = data.min()
        max_val = data.max()
        
        counts, bin_edges = np.histogram(data, bins=bins, range=(min_val, max_val))
        
        return {
            'counts': counts.tolist(),
            'bin_edges': bin_edges.tolist(),
            'min': float(min_val),
            'max': float(max_val),
        }

    def get_pixel_value(self, x, y, frame=0):
        if self.pixel_array is None:
            return None
        
        shape = self.pixel_array.shape
        
        if len(shape) == 2:
            if 0 <= y < shape[0] and 0 <= x < shape[1]:
                return int(self.pixel_array[y, x])
        elif len(shape) == 3:
            if 0 <= frame < shape[0] and 0 <= y < shape[1] and 0 <= x < shape[2]:
                return int(self.pixel_array[frame, y, x])
        
        return None

    def get_roi_values(self, x1, y1, x2, y2, frame=0):
        if self.pixel_array is None:
            return None
        
        shape = self.pixel_array.shape
        
        if len(shape) == 2:
            roi = self.pixel_array[y1:y2+1, x1:x2+1]
        elif len(shape) == 3:
            roi = self.pixel_array[frame, y1:y2+1, x1:x2+1]
        else:
            return None
        
        return {
            'min': float(roi.min()),
            'max': float(roi.max()),
            'mean': float(roi.mean()),
            'std': float(roi.std()),
            'median': float(np.median(roi)),
        }


def get_dicom_processor(image_instance):
    if image_instance.format != 'dicom':
        return None
    
    try:
        file_path = image_instance.file.path
        return DicomProcessor(dicom_path=file_path)
    except Exception as e:
        print(f"Error creating DICOM processor: {e}")
        return None
