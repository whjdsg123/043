import os
from rest_framework import viewsets, permissions, status, parsers
from rest_framework.decorators import action
from rest_framework.response import Response
from django.shortcuts import get_object_or_404
from django.db import transaction
from django.conf import settings

from .models import Image, ImageSeries, ImageTag, ImageStatus
from .serializers import (
    ImageListSerializer,
    ImageDetailSerializer,
    ImageUploadSerializer,
    ImageUpdateSerializer,
    BatchUploadSerializer,
    ImageSeriesSerializer,
    ImageTagSerializer,
    QualityControlImageSerializer,
)
from .utils import get_image_info, validate_image_file
from projects.models import Project
from projects.permissions import IsProjectCreatorOrAdmin, CanViewProject


class ImageViewSet(viewsets.ModelViewSet):
    queryset = Image.objects.select_related('project', 'uploader').prefetch_related('tags')
    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [parsers.MultiPartParser, parsers.FormParser, parsers.JSONParser]

    def get_serializer_class(self):
        if self.action == 'list':
            return ImageListSerializer
        elif self.action == 'retrieve':
            return ImageDetailSerializer
        elif self.action == 'create':
            return ImageUploadSerializer
        elif self.action in ['update', 'partial_update']:
            return ImageUpdateSerializer
        return ImageDetailSerializer

    def get_permissions(self):
        if self.action in ['list', 'retrieve', 'info']:
            return [CanViewProject()]
        elif self.action in ['create', 'batch_upload', 'destroy']:
            return [IsProjectCreatorOrAdmin()]
        return [permissions.IsAuthenticated()]

    def get_queryset(self):
        queryset = super().get_queryset()
        project_id = self.kwargs.get('project_pk')
        
        if project_id:
            queryset = queryset.filter(project_id=project_id)
        
        status = self.request.query_params.get('status')
        if status:
            queryset = queryset.filter(status=status)
        
        is_qc = self.request.query_params.get('is_quality_control')
        if is_qc is not None:
            queryset = queryset.filter(is_quality_control=is_qc.lower() == 'true')
        
        search = self.request.query_params.get('search')
        if search:
            queryset = queryset.filter(name__icontains=search)
        
        return queryset.order_by('-created_at')

    @transaction.atomic
    def create(self, request, project_pk=None):
        project = get_object_or_404(Project, pk=project_pk)
        
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        file_obj = serializer.validated_data['file']
        name = serializer.validated_data.get('name') or os.path.splitext(file_obj.name)[0]
        
        format, info = get_image_info(file_obj)
        if not format:
            return Response(
                {'error': '无法识别的影像格式'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        image = Image.objects.create(
            project=project,
            uploader=request.user,
            name=name,
            original_filename=file_obj.name,
            file=file_obj,
            format=format,
            width=info.get('width'),
            height=info.get('height'),
            channels=info.get('channels'),
            file_size=file_obj.size,
            dicom_metadata=info.get('metadata'),
            default_window_level=info.get('window_level'),
            default_window_width=info.get('window_width'),
            pixel_spacing_x=info.get('pixel_spacing_x'),
            pixel_spacing_y=info.get('pixel_spacing_y'),
        )
        
        if info.get('thumbnail'):
            image.thumbnail = info['thumbnail']
            image.save()
        
        project.image_count += 1
        project.save()
        
        return Response(
            ImageDetailSerializer(image, context={'request': request}).data,
            status=status.HTTP_201_CREATED
        )

    @transaction.atomic
    @action(detail=False, methods=['post'])
    def batch_upload(self, request, project_pk=None):
        project = get_object_or_404(Project, pk=project_pk)
        
        serializer = BatchUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        files = serializer.validated_data['files']
        results = []
        errors = []
        
        for file_obj in files:
            try:
                valid, error = validate_image_file(file_obj)
                if not valid:
                    errors.append({'filename': file_obj.name, 'error': error})
                    continue
                
                format, info = get_image_info(file_obj)
                if not format:
                    errors.append({'filename': file_obj.name, 'error': '无法识别的影像格式'})
                    continue
                
                name = os.path.splitext(file_obj.name)[0]
                
                image = Image.objects.create(
                    project=project,
                    uploader=request.user,
                    name=name,
                    original_filename=file_obj.name,
                    file=file_obj,
                    format=format,
                    width=info.get('width'),
                    height=info.get('height'),
                    channels=info.get('channels'),
                    file_size=file_obj.size,
                    dicom_metadata=info.get('metadata'),
                    default_window_level=info.get('window_level'),
                    default_window_width=info.get('window_width'),
                    pixel_spacing_x=info.get('pixel_spacing_x'),
                    pixel_spacing_y=info.get('pixel_spacing_y'),
                )
                
                if info.get('thumbnail'):
                    image.thumbnail = info['thumbnail']
                    image.save()
                
                results.append({
                    'id': str(image.id),
                    'name': image.name,
                    'filename': file_obj.name,
                    'status': 'success'
                })
                
            except Exception as e:
                errors.append({'filename': file_obj.name, 'error': str(e)})
        
        if results:
            project.image_count += len(results)
            project.save()
        
        return Response({
            'uploaded_count': len(results),
            'error_count': len(errors),
            'results': results,
            'errors': errors,
        })

    @action(detail=True, methods=['get'])
    def info(self, request, project_pk=None, pk=None):
        image = self.get_object()
        return Response(ImageDetailSerializer(image, context={'request': request}).data)

    @action(detail=True, methods=['post'])
    def update_status(self, request, project_pk=None, pk=None):
        image = self.get_object()
        new_status = request.data.get('status')
        
        if new_status not in dict(ImageStatus.choices):
            return Response(
                {'error': '无效的状态值'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        image.status = new_status
        image.save()
        
        return Response({'status': image.status, 'message': '状态已更新'})

    @action(detail=False, methods=['get'])
    def stats(self, request, project_pk=None):
        project = get_object_or_404(Project, pk=project_pk)
        queryset = self.get_queryset().filter(project=project)
        
        stats = {
            'total': queryset.count(),
            'by_status': {},
            'qc_count': queryset.filter(is_quality_control=True).count(),
        }
        
        for status_value, status_label in ImageStatus.choices:
            count = queryset.filter(status=status_value).count()
            if count > 0:
                stats['by_status'][status_value] = {
                    'label': status_label,
                    'count': count
                }
        
        return Response(stats)


class ImageSeriesViewSet(viewsets.ModelViewSet):
    serializer_class = ImageSeriesSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        project_id = self.kwargs.get('project_pk')
        return ImageSeries.objects.filter(project_id=project_id).order_by('-created_at')

    def get_permissions(self):
        if self.action in ['list', 'retrieve']:
            return [CanViewProject()]
        return [IsProjectCreatorOrAdmin()]

    def perform_create(self, serializer):
        project = get_object_or_404(Project, pk=self.kwargs.get('project_pk'))
        serializer.save(project=project)


class ImageTagViewSet(viewsets.ModelViewSet):
    serializer_class = ImageTagSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        image_id = self.kwargs.get('image_pk')
        return ImageTag.objects.filter(image_id=image_id).order_by('-created_at')

    def get_permissions(self):
        if self.action in ['list', 'retrieve']:
            return [CanViewProject()]
        return [IsProjectCreatorOrAdmin()]

    def perform_create(self, serializer):
        image = get_object_or_404(Image, pk=self.kwargs.get('image_pk'))
        serializer.save(image=image)
