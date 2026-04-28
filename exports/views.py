import os
import tempfile
import zipfile
import shutil
from datetime import datetime, timedelta
from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action
from rest_framework.response import Response
from django.shortcuts import get_object_or_404
from django.db import transaction
from django.conf import settings
from django.db.models import Q
from django.http import HttpResponse, FileResponse
from django.utils import timezone

from .models import Export, ExportStatus, ExportFormat
from .serializers import (
    ExportSerializer,
    ExportCreateSerializer,
    ExportStatisticsSerializer,
)
from .exporters.coco import COCOExporter
from .exporters.yolo import YOLOExporter
from projects.models import Project
from projects.permissions import IsProjectCreatorOrAdmin, CanViewProject


class ExportViewSet(viewsets.ModelViewSet):
    serializer_class = ExportSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        queryset = Export.objects.select_related(
            'project', 'creator'
        )
        
        project_id = self.kwargs.get('project_pk')
        if project_id:
            queryset = queryset.filter(project_id=project_id)
        
        status_filter = self.request.query_params.get('status')
        if status_filter:
            queryset = queryset.filter(status=status_filter)
        
        format_filter = self.request.query_params.get('format')
        if format_filter:
            queryset = queryset.filter(format=format_filter)
        
        if not self.request.user.is_admin:
            queryset = queryset.filter(
                Q(creator=self.request.user) |
                Q(project__creator=self.request.user) |
                Q(project__members__user=self.request.user)
            ).distinct()
        
        return queryset.order_by('-created_at')

    def get_serializer_class(self):
        if self.action == 'create':
            return ExportCreateSerializer
        return ExportSerializer

    def get_permissions(self):
        if self.action in ['list', 'retrieve', 'download']:
            return [CanViewProject()]
        return [IsProjectCreatorOrAdmin()]

    @transaction.atomic
    def create(self, request, project_pk=None, *args, **kwargs):
        project = get_object_or_404(Project, pk=project_pk)
        
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        export = Export.objects.create(
            project=project,
            creator=request.user,
            **serializer.validated_data
        )
        
        return Response(
            ExportSerializer(export, context={'request': request}).data,
            status=status.HTTP_201_CREATED
        )

    @action(detail=True, methods=['post'])
    def start(self, request, project_pk=None, pk=None):
        export = self.get_object()
        
        if export.status not in [ExportStatus.PENDING, ExportStatus.FAILED]:
            return Response(
                {'error': f'导出任务状态不允许启动: {export.get_status_display()}'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        export.status = ExportStatus.PROCESSING
        export.started_at = timezone.now()
        export.save()
        
        try:
            if export.format == ExportFormat.COCO:
                exporter = COCOExporter(export.project, export)
                result = self._export_coco(export, exporter)
            elif export.format == ExportFormat.YOLO:
                exporter = YOLOExporter(export.project, export)
                result = self._export_yolo(export, exporter)
            else:
                export.status = ExportStatus.FAILED
                export.error_message = f'不支持的导出格式: {export.format}'
                export.save()
                return Response(
                    {'error': export.error_message},
                    status=status.HTTP_400_BAD_REQUEST
                )
            
            export.status = ExportStatus.COMPLETED
            export.completed_at = timezone.now()
            export.expires_at = timezone.now() + timedelta(days=7)
            export.save()
            
            return Response({
                'export_id': str(export.id),
                'status': export.status,
                'exported_images': export.exported_images,
                'exported_annotations': export.exported_annotations,
                'file_size': export.file_size,
            })
            
        except Exception as e:
            export.status = ExportStatus.FAILED
            export.error_message = str(e)
            export.save()
            return Response(
                {'error': str(e)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

    def _export_coco(self, export, exporter):
        export_dir = os.path.join(settings.MEDIA_ROOT, 'exports', 'projects', str(export.project.id))
        os.makedirs(export_dir, exist_ok=True)
        
        if export.export_settings.get('create_zip', True):
            zip_path = os.path.join(export_dir, f'{export.id}.zip')
            zip_path, exported_images, exported_annotations = exporter.export_to_zip(
                zip_path,
                filters=export.filters,
                settings=export.export_settings
            )
            
            export.file.name = f'exports/projects/{export.project.id}/{export.id}.zip'
            export.file_size = os.path.getsize(zip_path)
        else:
            json_path = os.path.join(export_dir, f'{export.id}.json')
            coco_data, exported_images, exported_annotations = exporter.export(
                filters=export.filters,
                settings=export.export_settings
            )
            
            import json
            with open(json_path, 'w', encoding='utf-8') as f:
                json.dump(coco_data, f, indent=2, ensure_ascii=False)
            
            export.file.name = f'exports/projects/{export.project.id}/{export.id}.json'
            export.file_size = os.path.getsize(json_path)
        
        export.exported_images = exported_images
        export.exported_annotations = exported_annotations
        export.total_images = exported_images
        export.total_annotations = exported_annotations
        export.save()
        
        return {
            'images': exported_images,
            'annotations': exported_annotations,
        }

    def _export_yolo(self, export, exporter):
        export_dir = os.path.join(settings.MEDIA_ROOT, 'exports', 'projects', str(export.project.id))
        os.makedirs(export_dir, exist_ok=True)
        
        zip_path = os.path.join(export_dir, f'{export.id}.zip')
        zip_path, exported_images, exported_annotations = exporter.export_to_zip(
            zip_path,
            filters=export.filters,
            settings=export.export_settings
        )
        
        export.file.name = f'exports/projects/{export.project.id}/{export.id}.zip'
        export.file_size = os.path.getsize(zip_path)
        export.exported_images = exported_images
        export.exported_annotations = exported_annotations
        export.total_images = exported_images
        export.total_annotations = exported_annotations
        export.save()
        
        return {
            'images': exported_images,
            'annotations': exported_annotations,
        }

    @action(detail=True, methods=['get'])
    def download(self, request, project_pk=None, pk=None):
        export = self.get_object()
        
        if export.status != ExportStatus.COMPLETED:
            return Response(
                {'error': '导出任务未完成'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        if not export.file or not os.path.exists(export.file.path):
            return Response(
                {'error': '导出文件不存在'},
                status=status.HTTP_404_NOT_FOUND
            )
        
        if export.expires_at and timezone.now() > export.expires_at:
            return Response(
                {'error': '导出文件已过期'},
                status=status.HTTP_410_GONE
            )
        
        file_name = f'{export.name}_{export.format}.zip'
        if export.format == ExportFormat.COCO and not export.export_settings.get('create_zip', True):
            file_name = f'{export.name}_{export.format}.json'
        
        response = FileResponse(
            open(export.file.path, 'rb'),
            as_attachment=True,
            filename=file_name
        )
        response['Content-Length'] = export.file_size
        
        return response

    @action(detail=True, methods=['get'])
    def progress(self, request, project_pk=None, pk=None):
        export = self.get_object()
        
        return Response({
            'id': str(export.id),
            'status': export.status,
            'status_display': export.get_status_display(),
            'total_images': export.total_images,
            'exported_images': export.exported_images,
            'total_annotations': export.total_annotations,
            'exported_annotations': export.exported_annotations,
            'progress': export.progress,
            'error_message': export.error_message,
            'started_at': export.started_at,
            'completed_at': export.completed_at,
            'file_size': export.file_size,
            'file_url': request.build_absolute_uri(export.file.url) if export.file else None,
        })

    @action(detail=False, methods=['get'])
    def statistics(self, request, project_pk=None):
        project = get_object_or_404(Project, pk=project_pk)
        
        exports = Export.objects.filter(project=project)
        
        total = exports.count()
        pending = exports.filter(status=ExportStatus.PENDING).count()
        processing = exports.filter(status=ExportStatus.PROCESSING).count()
        completed = exports.filter(status=ExportStatus.COMPLETED).count()
        failed = exports.filter(status=ExportStatus.FAILED).count()
        
        total_size = 0
        for exp in exports.filter(status=ExportStatus.COMPLETED):
            if exp.file_size:
                total_size += exp.file_size
        
        return Response({
            'total_exports': total,
            'pending_exports': pending,
            'processing_exports': processing,
            'completed_exports': completed,
            'failed_exports': failed,
            'total_size_mb': round(total_size / (1024 * 1024), 2),
        })

    @action(detail=False, methods=['post'])
    def export_coco_direct(self, request, project_pk=None):
        project = get_object_or_404(Project, pk=project_pk)
        
        exporter = COCOExporter(project)
        coco_data, exported_images, exported_annotations = exporter.export(
            filters=request.data.get('filters', {}),
            settings=request.data.get('settings', {})
        )
        
        return Response({
            'data': coco_data,
            'exported_images': exported_images,
            'exported_annotations': exported_annotations,
        })

    @action(detail=False, methods=['post'])
    def export_yolo_direct(self, request, project_pk=None):
        project = get_object_or_404(Project, pk=project_pk)
        
        exporter = YOLOExporter(project)
        export_data = exporter.export(
            filters=request.data.get('filters', {}),
            settings=request.data.get('settings', {})
        )
        
        return Response({
            'data': export_data,
            'exported_images': export_data.get('exported_images', 0),
            'exported_annotations': export_data.get('exported_annotations', 0),
        })
