import os
import base64
import numpy as np
import cv2
from io import BytesIO
from PIL import Image as PILImage
from rest_framework import viewsets, permissions, status, parsers
from rest_framework.decorators import action
from rest_framework.response import Response
from django.shortcuts import get_object_or_404
from django.db import transaction
from django.db.models import Q
from django.conf import settings
from django.http import HttpResponse

from .models import (
    VolumeData,
    Annotation3D,
    Annotation3DType,
    SliceAnnotation,
    SliceOrientation,
    MPRConfig,
    VolumeMeasurement,
    VolumeType,
)
from .serializers import (
    VolumeDataSerializer,
    Annotation3DSerializer,
    Annotation3DCreateSerializer,
    SliceAnnotationSerializer,
    MPRConfigSerializer,
    VolumeMeasurementSerializer,
    VolumeStatisticsSerializer,
    CoordinateConvertSerializer,
)
from projects.models import Project
from projects.permissions import IsProjectCreatorOrAdmin, CanViewProject
from images.dicom_processor import get_dicom_processor


class VolumeDataViewSet(viewsets.ModelViewSet):
    serializer_class = VolumeDataSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        queryset = VolumeData.objects.select_related(
            'project', 'created_by'
        ).prefetch_related('annotations_3d')
        
        project_id = self.kwargs.get('project_pk')
        if project_id:
            queryset = queryset.filter(project_id=project_id)
        
        volume_type = self.request.query_params.get('volume_type')
        if volume_type:
            queryset = queryset.filter(volume_type=volume_type)
        
        return queryset.order_by('-created_at')

    def get_permissions(self):
        if self.action in ['list', 'retrieve', 'info', 'slice', 'mpr_info', 'coordinates', 'statistics']:
            return [CanViewProject()]
        elif self.action in ['create', 'destroy', 'update', 'partial_update']:
            return [IsProjectCreatorOrAdmin()]
        return [permissions.IsAuthenticated()]

    @transaction.atomic
    def create(self, request, project_pk=None):
        project = get_object_or_404(Project, pk=project_pk)
        
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        volume = serializer.save(
            project=project,
            created_by=request.user
        )
        
        return Response(
            VolumeDataSerializer(volume, context={'request': request}).data,
            status=status.HTTP_201_CREATED
        )

    @action(detail=True, methods=['get'])
    def info(self, request, project_pk=None, pk=None):
        volume = self.get_object()
        return Response(VolumeDataSerializer(volume, context={'request': request}).data)

    @action(detail=True, methods=['get'])
    def slice(self, request, project_pk=None, pk=None):
        volume = self.get_object()
        
        try:
            orientation = request.query_params.get('orientation', SliceOrientation.AXIAL)
            slice_index = int(request.query_params.get('slice', '0'))
            format = request.query_params.get('format', 'png')
            show_annotations = request.query_params.get('show_annotations', 'false').lower() == 'true'
        except (ValueError, TypeError):
            return Response(
                {'error': '无效的切片参数'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        window_level = request.query_params.get('window_level')
        window_width = request.query_params.get('window_width')
        
        if window_level is not None:
            try:
                window_level = float(window_level)
            except (ValueError, TypeError):
                window_level = None
        if window_width is not None:
            try:
                window_width = float(window_width)
            except (ValueError, TypeError):
                window_width = None
        
        if window_level is None or window_width is None:
            if volume.default_window_level is not None and volume.default_window_width is not None:
                window_level = volume.default_window_level
                window_width = volume.default_window_width
        
        try:
            slice_data = self._render_slice(
                volume, orientation, slice_index,
                window_level, window_width,
                show_annotations
            )
            
            if slice_data is None:
                return Response(
                    {'error': '切片不存在'},
                    status=status.HTTP_404_NOT_FOUND
                )
            
            return self._image_to_response(slice_data, format)
            
        except Exception as e:
            return Response(
                {'error': f'渲染切片失败: {str(e)}'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

    def _render_slice(self, volume, orientation, slice_index, window_level, window_width, show_annotations):
        if volume.image and volume.image.format == 'dicom':
            processor = get_dicom_processor(volume.image)
            if not processor:
                return None
            
            pixel_array = processor.get_pixel_array()
            if pixel_array is None:
                return None
            
            if len(pixel_array.shape) == 3:
                if orientation == SliceOrientation.AXIAL:
                    if slice_index < 0 or slice_index >= pixel_array.shape[0]:
                        return None
                    slice_data = pixel_array[slice_index, :, :]
                elif orientation == SliceOrientation.SAGITTAL:
                    if slice_index < 0 or slice_index >= pixel_array.shape[2]:
                        return None
                    slice_data = pixel_array[:, :, slice_index]
                elif orientation == SliceOrientation.CORONAL:
                    if slice_index < 0 or slice_index >= pixel_array.shape[1]:
                        return None
                    slice_data = pixel_array[:, slice_index, :]
                else:
                    return None
            elif len(pixel_array.shape) == 2:
                slice_data = pixel_array
            else:
                return None
            
            if window_level is not None and window_width is not None:
                min_val = window_level - window_width / 2
                max_val = window_level + window_width / 2
                slice_data = np.clip((slice_data.astype(np.float32) - min_val) / (max_val - min_val) * 255, 0, 255)
                slice_data = slice_data.astype(np.uint8)
            else:
                if slice_data.dtype != np.uint8:
                    min_val = slice_data.min()
                    max_val = slice_data.max()
                    if max_val > min_val:
                        slice_data = ((slice_data - min_val) / (max_val - min_val) * 255).astype(np.uint8)
                    else:
                        slice_data = np.zeros_like(slice_data, dtype=np.uint8)
            
            return slice_data
        
        return None

    def _image_to_response(self, img_arr, format='png'):
        if len(img_arr.shape) == 3 and img_arr.shape[2] == 3:
            img_arr = cv2.cvtColor(img_arr, cv2.COLOR_BGR2RGB)
        elif len(img_arr.shape) == 3 and img_arr.shape[2] == 4:
            img_arr = cv2.cvtColor(img_arr, cv2.COLOR_BGRA2RGBA)
        
        pil_img = PILImage.fromarray(img_arr.astype('uint8'))
        output = BytesIO()
        
        if format.lower() == 'jpeg':
            if len(img_arr.shape) == 3 and img_arr.shape[2] == 4:
                pil_img = pil_img.convert('RGB')
            pil_img.save(output, format='JPEG', quality=90)
            content_type = 'image/jpeg'
        else:
            pil_img.save(output, format='PNG')
            content_type = 'image/png'
        
        output.seek(0)
        return HttpResponse(output.getvalue(), content_type=content_type)

    @action(detail=True, methods=['get'])
    def mpr_info(self, request, project_pk=None, pk=None):
        volume = self.get_object()
        
        axial_slices = volume.depth
        sagittal_slices = volume.width
        coronal_slices = volume.height
        
        return Response({
            'volume_id': str(volume.id),
            'orientations': {
                SliceOrientation.AXIAL: {
                    'name': '轴位',
                    'slices': axial_slices,
                    'default_position': axial_slices // 2,
                },
                SliceOrientation.SAGITTAL: {
                    'name': '矢状位',
                    'slices': sagittal_slices,
                    'default_position': sagittal_slices // 2,
                },
                SliceOrientation.CORONAL: {
                    'name': '冠状位',
                    'slices': coronal_slices,
                    'default_position': coronal_slices // 2,
                },
            },
            'window_settings': {
                'default_window_level': volume.default_window_level,
                'default_window_width': volume.default_window_width,
            },
        })

    @action(detail=True, methods=['post'])
    def coordinates(self, request, project_pk=None, pk=None):
        volume = self.get_object()
        
        serializer = CoordinateConvertSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        direction = serializer.validated_data['direction']
        x = serializer.validated_data['x']
        y = serializer.validated_data['y']
        z = serializer.validated_data['z']
        
        if direction == 'voxel_to_world':
            wx, wy, wz = volume.voxel_to_world(x, y, z)
            return Response({
                'direction': 'voxel_to_world',
                'voxel': {'x': x, 'y': y, 'z': z},
                'world': {'x': wx, 'y': wy, 'z': wz},
                'unit': 'mm',
            })
        else:
            vx, vy, vz = volume.world_to_voxel(x, y, z)
            return Response({
                'direction': 'world_to_voxel',
                'world': {'x': x, 'y': y, 'z': z},
                'voxel': {'x': vx, 'y': vy, 'z': vz},
                'unit': 'voxel',
            })

    @action(detail=False, methods=['get'])
    def statistics(self, request, project_pk=None):
        project = get_object_or_404(Project, pk=project_pk)
        
        volumes = VolumeData.objects.filter(project=project)
        
        stats = {
            'total_volumes': volumes.count(),
            'total_annotations': sum(v.annotation_count for v in volumes),
            'total_measurements': VolumeMeasurement.objects.filter(volume__project=project).count(),
            'by_type': {},
        }
        
        for vt, vt_label in VolumeType.choices:
            count = volumes.filter(volume_type=vt).count()
            if count > 0:
                stats['by_type'][vt] = {
                    'label': vt_label,
                    'count': count
                }
        
        return Response(stats)


class Annotation3DViewSet(viewsets.ModelViewSet):
    serializer_class = Annotation3DSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        queryset = Annotation3D.objects.select_related(
            'volume', 'label', 'created_by', 'modified_by'
        )
        
        volume_id = self.kwargs.get('volume_pk')
        if volume_id:
            queryset = queryset.filter(volume_id=volume_id)
        
        label_id = self.request.query_params.get('label')
        if label_id:
            queryset = queryset.filter(label_id=label_id)
        
        annotation_type = self.request.query_params.get('annotation_type')
        if annotation_type:
            queryset = queryset.filter(annotation_type=annotation_type)
        
        is_verified = self.request.query_params.get('is_verified')
        if is_verified is not None:
            queryset = queryset.filter(is_verified=is_verified.lower() == 'true')
        
        is_hidden = self.request.query_params.get('is_hidden')
        if is_hidden is not None:
            queryset = queryset.filter(is_hidden=is_hidden.lower() == 'true')
        
        return queryset.order_by('-created_at')

    def get_serializer_class(self):
        if self.action == 'create':
            return Annotation3DCreateSerializer
        return Annotation3DSerializer

    def get_permissions(self):
        if self.action in ['list', 'retrieve']:
            return [CanViewProject()]
        return [permissions.IsAuthenticated()]

    @transaction.atomic
    def create(self, request, volume_pk=None, project_pk=None):
        volume = get_object_or_404(VolumeData, pk=volume_pk)
        
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        annotation = serializer.save(
            volume=volume,
            created_by=request.user,
            modified_by=request.user
        )
        
        volume.annotation_count = volume.annotations_3d.count()
        volume.save()
        
        return Response(
            Annotation3DSerializer(annotation, context={'request': request}).data,
            status=status.HTTP_201_CREATED
        )

    @transaction.atomic
    def update(self, request, *args, **kwargs):
        partial = kwargs.pop('partial', False)
        instance = self.get_object()
        
        serializer = self.get_serializer(instance, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        
        annotation = serializer.save(modified_by=request.user)
        
        return Response(Annotation3DSerializer(annotation, context={'request': request}).data)

    @transaction.atomic
    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        volume = instance.volume
        
        self.perform_destroy(instance)
        
        volume.annotation_count = volume.annotations_3d.count()
        volume.save()
        
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=['post'])
    @transaction.atomic
    def verify(self, request, volume_pk=None, pk=None, project_pk=None):
        annotation = self.get_object()
        
        annotation.is_verified = True
        annotation.modified_by = request.user
        annotation.save()
        
        return Response({
            'status': 'verified',
            'message': '标注已验证'
        })

    @action(detail=True, methods=['post'])
    @transaction.atomic
    def toggle_visibility(self, request, volume_pk=None, pk=None, project_pk=None):
        annotation = self.get_object()
        
        annotation.is_hidden = not annotation.is_hidden
        annotation.save()
        
        return Response({
            'id': str(annotation.id),
            'is_hidden': annotation.is_hidden,
            'message': '可见性已切换'
        })

    @action(detail=True, methods=['post'])
    @transaction.atomic
    def toggle_lock(self, request, volume_pk=None, pk=None, project_pk=None):
        annotation = self.get_object()
        
        annotation.is_locked = not annotation.is_locked
        annotation.save()
        
        return Response({
            'id': str(annotation.id),
            'is_locked': annotation.is_locked,
            'message': '锁定状态已切换'
        })


class SliceAnnotationViewSet(viewsets.ModelViewSet):
    serializer_class = SliceAnnotationSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        queryset = SliceAnnotation.objects.select_related(
            'volume', 'label', 'created_by', 'annotation_3d'
        )
        
        volume_id = self.kwargs.get('volume_pk')
        if volume_id:
            queryset = queryset.filter(volume_id=volume_id)
        
        orientation = self.request.query_params.get('orientation')
        if orientation:
            queryset = queryset.filter(orientation=orientation)
        
        slice_index = self.request.query_params.get('slice')
        if slice_index:
            try:
                queryset = queryset.filter(slice_index=int(slice_index))
            except ValueError:
                pass
        
        return queryset.order_by('slice_index', 'created_at')

    def get_permissions(self):
        if self.action in ['list', 'retrieve']:
            return [CanViewProject()]
        return [permissions.IsAuthenticated()]

    @transaction.atomic
    def create(self, request, volume_pk=None, project_pk=None):
        volume = get_object_or_404(VolumeData, pk=volume_pk)
        
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        annotation = serializer.save(
            volume=volume,
            created_by=request.user
        )
        
        return Response(
            SliceAnnotationSerializer(annotation, context={'request': request}).data,
            status=status.HTTP_201_CREATED
        )


class MPRConfigViewSet(viewsets.ModelViewSet):
    serializer_class = MPRConfigSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        queryset = MPRConfig.objects.select_related('volume', 'created_by')
        
        volume_id = self.kwargs.get('volume_pk')
        if volume_id:
            queryset = queryset.filter(volume_id=volume_id)
        
        user = self.request.user
        if not user.is_admin:
            queryset = queryset.filter(
                Q(is_private=False) | Q(created_by=user)
            )
        
        return queryset.order_by('-is_default', '-created_at')

    def get_permissions(self):
        if self.action in ['list', 'retrieve']:
            return [CanViewProject()]
        return [permissions.IsAuthenticated()]

    @transaction.atomic
    def create(self, request, volume_pk=None, project_pk=None):
        volume = get_object_or_404(VolumeData, pk=volume_pk)
        
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        is_default = serializer.validated_data.get('is_default', False)
        if is_default:
            MPRConfig.objects.filter(volume=volume, is_default=True).update(is_default=False)
        
        config = serializer.save(
            volume=volume,
            created_by=request.user
        )
        
        return Response(
            MPRConfigSerializer(config, context={'request': request}).data,
            status=status.HTTP_201_CREATED
        )

    @action(detail=True, methods=['post'])
    @transaction.atomic
    def set_default(self, request, volume_pk=None, pk=None, project_pk=None):
        config = self.get_object()
        
        MPRConfig.objects.filter(volume=config.volume, is_default=True).update(is_default=False)
        
        config.is_default = True
        config.save()
        
        return Response({
            'id': str(config.id),
            'is_default': True,
            'message': '已设为默认配置'
        })


class VolumeMeasurementViewSet(viewsets.ModelViewSet):
    serializer_class = VolumeMeasurementSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        queryset = VolumeMeasurement.objects.select_related(
            'volume', 'annotation_3d', 'created_by'
        )
        
        volume_id = self.kwargs.get('volume_pk')
        if volume_id:
            queryset = queryset.filter(volume_id=volume_id)
        
        measurement_type = self.request.query_params.get('measurement_type')
        if measurement_type:
            queryset = queryset.filter(measurement_type=measurement_type)
        
        return queryset.order_by('-created_at')

    def get_permissions(self):
        if self.action in ['list', 'retrieve']:
            return [CanViewProject()]
        return [permissions.IsAuthenticated()]

    @transaction.atomic
    def create(self, request, volume_pk=None, project_pk=None):
        volume = get_object_or_404(VolumeData, pk=volume_pk)
        
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        measurement = serializer.save(
            volume=volume,
            created_by=request.user
        )
        
        return Response(
            VolumeMeasurementSerializer(measurement, context={'request': request}).data,
            status=status.HTTP_201_CREATED
        )
