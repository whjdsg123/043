import os
import tempfile
import zipfile
import shutil
from django.utils import timezone

from annotations.models import Annotation, AnnotationStatus, AnnotationType
from projects.models import Label
from images.models import Image


class YOLOExporter:
    def __init__(self, project, export_instance=None):
        self.project = project
        self.export_instance = export_instance
        self.category_map = {}
        
    def _build_category_map(self):
        labels = Label.objects.filter(project=self.project, is_active=True).order_by('sort_order', 'name')
        
        for i, label in enumerate(labels):
            self.category_map[str(label.id)] = i
        
        return self.category_map
    
    def _convert_annotation_to_yolo(self, annotation, image_width, image_height):
        if not image_width or not image_height:
            return None
        
        annotation_type = annotation.type
        coordinates = annotation.coordinates
        
        class_id = self.category_map.get(str(annotation.label.id), -1) if annotation.label else -1
        if class_id == -1:
            return None
        
        if annotation_type == AnnotationType.RECTANGLE:
            x = coordinates.get('x', 0)
            y = coordinates.get('y', 0)
            width = coordinates.get('width', 0)
            height = coordinates.get('height', 0)
            
            x_center = (x + width / 2) / image_width
            y_center = (y + height / 2) / image_height
            norm_width = width / image_width
            norm_height = height / image_height
            
            return f"{class_id} {x_center:.6f} {y_center:.6f} {norm_width:.6f} {norm_height:.6f}"
        
        elif annotation_type == AnnotationType.POLYGON:
            points = coordinates.get('points', [])
            if len(points) < 3:
                return None
            
            normalized_points = []
            for point in points:
                x = point.get('x', 0) / image_width
                y = point.get('y', 0) / image_height
                normalized_points.extend([f"{x:.6f}", f"{y:.6f}"])
            
            return f"{class_id} {' '.join(normalized_points)}"
        
        elif annotation_type == AnnotationType.POINT:
            x = coordinates.get('x', 0) / image_width
            y = coordinates.get('y', 0) / image_height
            
            return f"{class_id} {x:.6f} {y:.6f}"
        
        elif annotation_type == AnnotationType.ELLIPSE:
            cx = coordinates.get('cx', 0)
            cy = coordinates.get('cy', 0)
            rx = coordinates.get('rx', 0)
            ry = coordinates.get('ry', 0)
            
            x_center = cx / image_width
            y_center = cy / image_height
            norm_width = rx * 2 / image_width
            norm_height = ry * 2 / image_height
            
            return f"{class_id} {x_center:.6f} {y_center:.6f} {norm_width:.6f} {norm_height:.6f}"
        
        return None
    
    def export(self, filters=None, settings=None):
        filters = filters or {}
        settings = settings or {}
        
        self._build_category_map()
        
        images_query = Image.objects.filter(project=self.project)
        
        status_filter = filters.get('status')
        if status_filter:
            if isinstance(status_filter, list):
                images_query = images_query.filter(status__in=status_filter)
            else:
                images_query = images_query.filter(status=status_filter)
        
        image_ids = filters.get('image_ids')
        if image_ids:
            images_query = images_query.filter(id__in=image_ids)
        
        labels = filters.get('labels')
        if labels:
            annotation_images = Annotation.objects.filter(
                image__project=self.project,
                label__id__in=labels
            ).values_list('image_id', flat=True).distinct()
            images_query = images_query.filter(id__in=annotation_images)
        
        exclude_qc = filters.get('exclude_quality_control', True)
        if exclude_qc:
            images_query = images_query.filter(is_quality_control=False)
        
        images_query = images_query.prefetch_related('annotations', 'annotations__label')
        
        total_images = images_query.count()
        if self.export_instance:
            self.export_instance.total_images = total_images
            self.export_instance.save()
        
        export_data = {
            'categories': [],
            'images': [],
            'annotations': [],
        }
        
        for i, (label_id, class_id) in enumerate(self.category_map.items()):
            try:
                label = Label.objects.get(id=label_id)
                export_data['categories'].append({
                    'id': class_id,
                    'name': label.name,
                })
            except Label.DoesNotExist:
                export_data['categories'].append({
                    'id': class_id,
                    'name': f'class_{class_id}',
                })
        
        exported_images = 0
        exported_annotations = 0
        
        for image in images_query.iterator():
            image_annotations = []
            
            annotations_query = image.annotations.filter(
                status__in=[
                    AnnotationStatus.APPROVED,
                    AnnotationStatus.SUBMITTED,
                    AnnotationStatus.COMPLETED,
                ]
            )
            
            if labels:
                annotations_query = annotations_query.filter(label__id__in=labels)
            
            for annotation in annotations_query.iterator():
                yolo_line = self._convert_annotation_to_yolo(
                    annotation,
                    image.width,
                    image.height
                )
                
                if yolo_line:
                    image_annotations.append(yolo_line)
                    exported_annotations += 1
            
            if image_annotations or settings.get('export_empty_images', False):
                export_data['images'].append({
                    'id': str(image.id),
                    'name': image.name,
                    'filename': image.original_filename or f'image_{exported_images}.jpg',
                    'width': image.width,
                    'height': image.height,
                    'annotations': image_annotations,
                })
                
                exported_images += 1
                
                if self.export_instance:
                    self.export_instance.exported_images = exported_images
                    self.export_instance.exported_annotations = exported_annotations
                    self.export_instance.save()
        
        export_data['exported_images'] = exported_images
        export_data['exported_annotations'] = exported_annotations
        
        return export_data
    
    def export_to_directory(self, output_dir, filters=None, settings=None):
        export_data = self.export(filters, settings)
        
        os.makedirs(output_dir, exist_ok=True)
        
        images_dir = os.path.join(output_dir, 'images')
        labels_dir = os.path.join(output_dir, 'labels')
        os.makedirs(images_dir, exist_ok=True)
        os.makedirs(labels_dir, exist_ok=True)
        
        with open(os.path.join(output_dir, 'classes.txt'), 'w', encoding='utf-8') as f:
            for cat in export_data['categories']:
                f.write(f"{cat['name']}\n")
        
        data_yaml_content = f"""# YOLO Dataset Configuration
# Generated at {timezone.now().isoformat()}

path: {output_dir}
train: images/train
val: images/val
test:

nc: {len(export_data['categories'])}
names: [{', '.join([f"'{cat['name']}'" for cat in export_data['categories']])}]
"""
        
        with open(os.path.join(output_dir, 'data.yaml'), 'w', encoding='utf-8') as f:
            f.write(data_yaml_content)
        
        for img_data in export_data['images']:
            base_name = os.path.splitext(img_data['filename'])[0]
            
            label_file = os.path.join(labels_dir, f"{base_name}.txt")
            with open(label_file, 'w', encoding='utf-8') as f:
                for ann_line in img_data['annotations']:
                    f.write(f"{ann_line}\n")
            
            if settings.get('include_images', False):
                try:
                    image = Image.objects.get(id=img_data['id'])
                    if image.file and os.path.exists(image.file.path):
                        dst_path = os.path.join(images_dir, img_data['filename'])
                        shutil.copy2(image.file.path, dst_path)
                except (Image.DoesNotExist, Exception):
                    pass
        
        return output_dir, export_data['exported_images'], export_data['exported_annotations']
    
    def export_to_zip(self, zip_path, filters=None, settings=None):
        with tempfile.TemporaryDirectory() as temp_dir:
            output_dir, exported_images, exported_annotations = self.export_to_directory(
                temp_dir, filters, settings
            )
            
            with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zipf:
                for root, dirs, files in os.walk(temp_dir):
                    for file in files:
                        file_path = os.path.join(root, file)
                        arcname = os.path.relpath(file_path, temp_dir)
                        zipf.write(file_path, arcname)
        
        return zip_path, exported_images, exported_annotations


class YOLOToCOCOConverter:
    @staticmethod
    def convert_yolo_annotation(
        yolo_line, image_width, image_height, category_offset=0
    ):
        parts = yolo_line.strip().split()
        if len(parts) < 5:
            return None
        
        class_id = int(parts[0]) + category_offset
        
        x_center = float(parts[1]) * image_width
        y_center = float(parts[2]) * image_height
        width = float(parts[3]) * image_width
        height = float(parts[4]) * image_height
        
        x = x_center - width / 2
        y = y_center - height / 2
        
        return {
            'category_id': class_id,
            'bbox': [x, y, width, height],
            'area': width * height,
            'segmentation': [
                [x, y, x + width, y, x + width, y + height, x, y + height]
            ],
            'iscrowd': 0,
        }
    
    @staticmethod
    def convert_polygon_annotation(
        yolo_line, image_width, image_height, category_offset=0
    ):
        parts = yolo_line.strip().split()
        if len(parts) < 3:
            return None
        
        class_id = int(parts[0]) + category_offset
        
        coords = list(map(float, parts[1:]))
        if len(coords) % 2 != 0:
            return None
        
        points = []
        for i in range(0, len(coords), 2):
            x = coords[i] * image_width
            y = coords[i + 1] * image_height
            points.extend([x, y])
        
        xs = points[::2]
        ys = points[1::2]
        min_x, max_x = min(xs), max(xs)
        min_y, max_y = min(ys), max(ys)
        
        bbox = [min_x, min_y, max_x - min_x, max_y - min_y]
        
        def polygon_area(points):
            area = 0
            n = len(points) // 2
            for i in range(n):
                j = (i + 1) % n
                area += points[2*i] * points[2*j+1]
                area -= points[2*j] * points[2*i+1]
            return abs(area) / 2
        
        return {
            'category_id': class_id,
            'bbox': bbox,
            'area': polygon_area(points),
            'segmentation': [points],
            'iscrowd': 0,
        }
