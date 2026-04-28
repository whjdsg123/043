import json
import os
import tempfile
import zipfile
from datetime import datetime
from django.utils import timezone
from django.conf import settings

from annotations.models import Annotation, AnnotationStatus, AnnotationType
from projects.models import Label
from images.models import Image


class COCOExporter:
    def __init__(self, project, export_instance=None):
        self.project = project
        self.export_instance = export_instance
        self.image_id_counter = 1
        self.annotation_id_counter = 1
        self.category_map = {}
        
        self.info = {
            'description': project.name,
            'url': '',
            'version': '1.0',
            'year': timezone.now().year,
            'contributor': project.creator.get_full_name() if project.creator else '',
            'date_created': timezone.now().isoformat()
        }
        
        self.licenses = [
            {
                'id': 1,
                'name': 'Unknown',
                'url': ''
            }
        ]
        
        self.images = []
        self.annotations = []
        self.categories = []

    def _build_category_map(self):
        labels = Label.objects.filter(project=self.project, is_active=True).order_by('sort_order', 'name')
        
        for i, label in enumerate(labels, 1):
            category_id = i
            self.category_map[str(label.id)] = category_id
            self.categories.append({
                'id': category_id,
                'name': label.name,
                'supercategory': label.parent.name if label.parent else '',
            })

    def _convert_annotation_to_coco(self, annotation, image_id):
        annotation_type = annotation.type
        coordinates = annotation.coordinates
        
        coco_annotation = {
            'id': self.annotation_id_counter,
            'image_id': image_id,
            'category_id': self.category_map.get(str(annotation.label.id), 0) if annotation.label else 0,
            'segmentation': [],
            'area': 0.0,
            'bbox': [],
            'iscrowd': 0,
            'attributes': annotation.attributes or {},
        }
        
        if annotation_type == AnnotationType.RECTANGLE:
            x = coordinates.get('x', 0)
            y = coordinates.get('y', 0)
            width = coordinates.get('width', 0)
            height = coordinates.get('height', 0)
            
            coco_annotation['bbox'] = [x, y, width, height]
            coco_annotation['segmentation'] = [
                [x, y, x + width, y, x + width, y + height, x, y + height]
            ]
            coco_annotation['area'] = width * height
        
        elif annotation_type == AnnotationType.POLYGON:
            points = coordinates.get('points', [])
            if len(points) >= 3:
                segmentation = []
                for point in points:
                    segmentation.extend([point.get('x', 0), point.get('y', 0)])
                
                coco_annotation['segmentation'] = [segmentation]
                
                coco_annotation['bbox'] = self._calculate_bbox_from_points(points)
                coco_annotation['area'] = self._calculate_polygon_area(points)
        
        elif annotation_type == AnnotationType.POINT:
            x = coordinates.get('x', 0)
            y = coordinates.get('y', 0)
            point_size = 5
            
            coco_annotation['bbox'] = [x - point_size, y - point_size, point_size * 2, point_size * 2]
            coco_annotation['segmentation'] = [
                [x - point_size, y - point_size, x + point_size, y - point_size, 
                 x + point_size, y + point_size, x - point_size, y + point_size]
            ]
            coco_annotation['area'] = point_size * point_size * 4
        
        elif annotation_type == AnnotationType.ELLIPSE:
            cx = coordinates.get('cx', 0)
            cy = coordinates.get('cy', 0)
            rx = coordinates.get('rx', 0)
            ry = coordinates.get('ry', 0)
            
            coco_annotation['bbox'] = [cx - rx, cy - ry, rx * 2, ry * 2]
            coco_annotation['area'] = 3.14159 * rx * ry
            
            segments = self._ellipse_to_segmentation(cx, cy, rx, ry)
            coco_annotation['segmentation'] = [segments]
        
        self.annotation_id_counter += 1
        return coco_annotation

    def _calculate_bbox_from_points(self, points):
        if not points:
            return [0, 0, 0, 0]
        
        xs = [p.get('x', 0) for p in points]
        ys = [p.get('y', 0) for p in points]
        
        min_x = min(xs)
        max_x = max(xs)
        min_y = min(ys)
        max_y = max(ys)
        
        return [min_x, min_y, max_x - min_x, max_y - min_y]

    def _calculate_polygon_area(self, points):
        if len(points) < 3:
            return 0
        
        area = 0
        n = len(points)
        
        for i in range(n):
            j = (i + 1) % n
            area += points[i].get('x', 0) * points[j].get('y', 0)
            area -= points[j].get('x', 0) * points[i].get('y', 0)
        
        return abs(area) / 2.0

    def _ellipse_to_segmentation(self, cx, cy, rx, ry, num_points=16):
        import math
        
        segments = []
        for i in range(num_points):
            theta = 2 * math.pi * i / num_points
            x = cx + rx * math.cos(theta)
            y = cy + ry * math.sin(theta)
            segments.extend([x, y])
        
        return segments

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
        
        images_query = images_query.prefetch_related(
            'annotations', 'annotations__label'
        )
        
        total_images = images_query.count()
        if self.export_instance:
            self.export_instance.total_images = total_images
            self.export_instance.save()
        
        exported_images = 0
        exported_annotations = 0
        
        for image in images_query.iterator():
            coco_image = {
                'id': self.image_id_counter,
                'width': image.width or 0,
                'height': image.height or 0,
                'file_name': image.original_filename or f'image_{self.image_id_counter}.jpg',
                'license': 1,
                'coco_url': '',
                'flickr_url': '',
                'date_captured': image.created_at.isoformat() if image.created_at else '',
            }
            
            self.images.append(coco_image)
            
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
                coco_ann = self._convert_annotation_to_coco(annotation, self.image_id_counter)
                if coco_ann['bbox']:
                    self.annotations.append(coco_ann)
                    exported_annotations += 1
            
            exported_images += 1
            self.image_id_counter += 1
            
            if self.export_instance:
                self.export_instance.exported_images = exported_images
                self.export_instance.exported_annotations = exported_annotations
                self.export_instance.save()
        
        coco_data = {
            'info': self.info,
            'licenses': self.licenses,
            'images': self.images,
            'annotations': self.annotations,
            'categories': self.categories,
        }
        
        return coco_data, exported_images, exported_annotations

    def export_to_file(self, output_path, filters=None, settings=None):
        coco_data, exported_images, exported_annotations = self.export(filters, settings)
        
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(coco_data, f, indent=2, ensure_ascii=False)
        
        return output_path, exported_images, exported_annotations

    def export_to_zip(self, zip_path, filters=None, settings=None):
        import shutil
        
        coco_data, exported_images, exported_annotations = self.export(filters, settings)
        
        with tempfile.TemporaryDirectory() as temp_dir:
            annotations_path = os.path.join(temp_dir, 'annotations')
            os.makedirs(annotations_path, exist_ok=True)
            
            instances_path = os.path.join(annotations_path, 'instances.json')
            with open(instances_path, 'w', encoding='utf-8') as f:
                json.dump(coco_data, f, indent=2, ensure_ascii=False)
            
            if settings.get('include_images', False):
                images_dir = os.path.join(temp_dir, 'images')
                os.makedirs(images_dir, exist_ok=True)
                
                for coco_image in self.images:
                    image = Image.objects.filter(
                        project=self.project,
                        original_filename=coco_image['file_name']
                    ).first()
                    
                    if image and image.file:
                        src_path = image.file.path
                        if os.path.exists(src_path):
                            dst_filename = os.path.basename(src_path)
                            dst_path = os.path.join(images_dir, dst_filename)
                            shutil.copy2(src_path, dst_path)
            
            with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zipf:
                for root, dirs, files in os.walk(temp_dir):
                    for file in files:
                        file_path = os.path.join(root, file)
                        arcname = os.path.relpath(file_path, temp_dir)
                        zipf.write(file_path, arcname)
        
        return zip_path, exported_images, exported_annotations
