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
from django.conf import settings
from django.http import HttpResponse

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
from .dicom_processor import DicomProcessor, get_dicom_processor
from .tile_cache import tile_cache, LargeImageRenderer, large_image_renderer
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
        if self.action in ['list', 'retrieve', 'info', 'dicom_metadata', 'window_settings', 'render', 'histogram', 'pixel_value', 'roi_stats']:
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

    @action(detail=True, methods=['get'])
    def dicom_metadata(self, request, project_pk=None, pk=None):
        image = self.get_object()
        
        if image.format != 'dicom':
            return Response(
                {'error': '非DICOM格式影像'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        try:
            processor = get_dicom_processor(image)
            if not processor:
                return Response(
                    {'error': '无法解析DICOM文件'},
                    status=status.HTTP_500_INTERNAL_SERVER_ERROR
                )
            
            metadata = processor.get_metadata()
            return Response({
                'image_id': str(image.id),
                'metadata': metadata,
                'window_settings': processor.get_window_settings(),
            })
        except Exception as e:
            return Response(
                {'error': f'解析DICOM元数据失败: {str(e)}'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

    @action(detail=True, methods=['get'])
    def window_settings(self, request, project_pk=None, pk=None):
        image = self.get_object()
        
        if image.format != 'dicom':
            return Response(
                {'error': '非DICOM格式影像'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        try:
            processor = get_dicom_processor(image)
            if not processor:
                return Response(
                    {'error': '无法解析DICOM文件'},
                    status=status.HTTP_500_INTERNAL_SERVER_ERROR
                )
            
            return Response(processor.get_window_settings())
        except Exception as e:
            return Response(
                {'error': f'获取窗宽窗位设置失败: {str(e)}'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

    @action(detail=True, methods=['get'])
    def render(self, request, project_pk=None, pk=None):
        image = self.get_object()
        
        window_level = request.query_params.get('window_level')
        window_width = request.query_params.get('window_width')
        format = request.query_params.get('format', 'png')
        quality = int(request.query_params.get('quality', '90'))
        
        try:
            if window_level is not None:
                window_level = float(window_level)
            if window_width is not None:
                window_width = float(window_width)
        except (ValueError, TypeError):
            return Response(
                {'error': '无效的窗宽窗位参数'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        if image.format == 'dicom':
            try:
                processor = get_dicom_processor(image)
                if not processor:
                    return Response(
                        {'error': '无法解析DICOM文件'},
                        status=status.HTTP_500_INTERNAL_SERVER_ERROR
                    )
                
                if format.lower() == 'jpeg':
                    image_bytes = processor.to_jpeg_bytes(window_level, window_width, quality)
                    content_type = 'image/jpeg'
                else:
                    image_bytes = processor.to_png_bytes(window_level, window_width)
                    content_type = 'image/png'
                
                if image_bytes is None:
                    return Response(
                        {'error': '无法渲染DICOM影像'},
                        status=status.HTTP_500_INTERNAL_SERVER_ERROR
                    )
                
                return HttpResponse(image_bytes, content_type=content_type)
                
            except Exception as e:
                return Response(
                    {'error': f'渲染DICOM影像失败: {str(e)}'},
                    status=status.HTTP_500_INTERNAL_SERVER_ERROR
                )
        else:
            if image.file:
                try:
                    from PIL import Image as PILImage
                    from io import BytesIO
                    
                    with PILImage.open(image.file.path) as pil_img:
                        output = BytesIO()
                        
                        if pil_img.mode in ['RGBA', 'P']:
                            pil_img = pil_img.convert('RGB')
                        
                        if format.lower() == 'jpeg':
                            pil_img.save(output, format='JPEG', quality=quality)
                            content_type = 'image/jpeg'
                        else:
                            pil_img.save(output, format='PNG')
                            content_type = 'image/png'
                        
                        output.seek(0)
                        return HttpResponse(output.getvalue(), content_type=content_type)
                except Exception as e:
                    return Response(
                        {'error': f'读取影像文件失败: {str(e)}'},
                        status=status.HTTP_500_INTERNAL_SERVER_ERROR
                    )
            
            return Response(
                {'error': '影像文件不存在'},
                status=status.HTTP_404_NOT_FOUND
            )

    @action(detail=True, methods=['get'])
    def histogram(self, request, project_pk=None, pk=None):
        image = self.get_object()
        
        bins = int(request.query_params.get('bins', '256'))
        
        if image.format != 'dicom':
            return Response(
                {'error': '仅DICOM格式支持直方图'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        try:
            processor = get_dicom_processor(image)
            if not processor:
                return Response(
                    {'error': '无法解析DICOM文件'},
                    status=status.HTTP_500_INTERNAL_SERVER_ERROR
                )
            
            histogram = processor.get_histogram(bins)
            if histogram is None:
                return Response(
                    {'error': '无法获取直方图数据'},
                    status=status.HTTP_500_INTERNAL_SERVER_ERROR
                )
            
            return Response(histogram)
        except Exception as e:
            return Response(
                {'error': f'获取直方图失败: {str(e)}'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

    @action(detail=True, methods=['get'])
    def pixel_value(self, request, project_pk=None, pk=None):
        image = self.get_object()
        
        x = request.query_params.get('x')
        y = request.query_params.get('y')
        frame = request.query_params.get('frame', '0')
        
        if x is None or y is None:
            return Response(
                {'error': '缺少坐标参数 x 和 y'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        try:
            x = int(x)
            y = int(y)
            frame = int(frame)
        except (ValueError, TypeError):
            return Response(
                {'error': '坐标参数必须为整数'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        if image.format != 'dicom':
            return Response(
                {'error': '仅DICOM格式支持像素值查询'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        try:
            processor = get_dicom_processor(image)
            if not processor:
                return Response(
                    {'error': '无法解析DICOM文件'},
                    status=status.HTTP_500_INTERNAL_SERVER_ERROR
                )
            
            value = processor.get_pixel_value(x, y, frame)
            
            if value is None:
                return Response(
                    {'error': '坐标超出影像范围'},
                    status=status.HTTP_400_BAD_REQUEST
                )
            
            return Response({
                'x': x,
                'y': y,
                'frame': frame,
                'value': value,
            })
        except Exception as e:
            return Response(
                {'error': f'获取像素值失败: {str(e)}'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

    @action(detail=True, methods=['get'])
    def roi_stats(self, request, project_pk=None, pk=None):
        image = self.get_object()
        
        x1 = request.query_params.get('x1')
        y1 = request.query_params.get('y1')
        x2 = request.query_params.get('x2')
        y2 = request.query_params.get('y2')
        frame = request.query_params.get('frame', '0')
        
        if None in [x1, y1, x2, y2]:
            return Response(
                {'error': '缺少ROI坐标参数 x1, y1, x2, y2'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        try:
            x1 = int(x1)
            y1 = int(y1)
            x2 = int(x2)
            y2 = int(y2)
            frame = int(frame)
        except (ValueError, TypeError):
            return Response(
                {'error': '坐标参数必须为整数'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        if image.format != 'dicom':
            return Response(
                {'error': '仅DICOM格式支持ROI统计'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        try:
            processor = get_dicom_processor(image)
            if not processor:
                return Response(
                    {'error': '无法解析DICOM文件'},
                    status=status.HTTP_500_INTERNAL_SERVER_ERROR
                )
            
            stats = processor.get_roi_values(x1, y1, x2, y2, frame)
            
            if stats is None:
                return Response(
                    {'error': 'ROI坐标超出影像范围'},
                    status=status.HTTP_400_BAD_REQUEST
                )
            
            return Response({
                'roi': {
                    'x1': x1, 'y1': y1,
                    'x2': x2, 'y2': y2,
                    'frame': frame,
                },
                'statistics': stats,
            })
        except Exception as e:
            return Response(
                {'error': f'获取ROI统计失败: {str(e)}'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

    def _load_image_data(self, image):
        if image.format == 'dicom':
            processor = get_dicom_processor(image)
            if not processor:
                return None
            return processor.get_pixel_array()
        else:
            if not image.file or not os.path.exists(image.file.path):
                return None
            try:
                img = cv2.imread(image.file.path, cv2.IMREAD_UNCHANGED)
                if img is None:
                    with PILImage.open(image.file.path) as pil_img:
                        img = np.array(pil_img)
                return img
            except Exception:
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
    def pyramid_info(self, request, project_pk=None, pk=None):
        image = self.get_object()
        
        width = image.width or 0
        height = image.height or 0
        
        if width == 0 or height == 0:
            return Response(
                {'error': '无法获取影像尺寸'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        tile_size = 256
        max_dim = max(width, height)
        num_levels = 0
        
        while max_dim >= tile_size:
            max_dim = max_dim // 2
            num_levels += 1
        num_levels += 1
        
        levels = []
        for level in range(num_levels):
            scale = 1.0 / (2 ** level)
            level_width = int(width * scale)
            level_height = int(height * scale)
            
            num_x = (level_width + tile_size - 1) // tile_size
            num_y = (level_height + tile_size - 1) // tile_size
            
            levels.append({
                'level': level,
                'scale': scale,
                'width': level_width,
                'height': level_height,
                'tiles_x': num_x,
                'tiles_y': num_y,
                'total_tiles': num_x * num_y,
            })
        
        return Response({
            'image_id': str(image.id),
            'original_size': {
                'width': width,
                'height': height,
            },
            'tile_size': tile_size,
            'num_levels': num_levels,
            'levels': levels,
        })

    @action(detail=True, methods=['get'])
    def tile(self, request, project_pk=None, pk=None):
        image = self.get_object()
        
        try:
            level = int(request.query_params.get('level', '0'))
            x = int(request.query_params.get('x', '0'))
            y = int(request.query_params.get('y', '0'))
            format = request.query_params.get('format', 'png')
        except (ValueError, TypeError):
            return Response(
                {'error': '无效的瓦片参数'},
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
            if image.default_window_level is not None and image.default_window_width is not None:
                window_level = image.default_window_level
                window_width = image.default_window_width
        
        cached_tile = tile_cache.get(
            str(image.id), level, x, y,
            window_level, window_width
        )
        
        if cached_tile is not None:
            return self._image_to_response(cached_tile, format)
        
        try:
            image_data = self._load_image_data(image)
            if image_data is None:
                return Response(
                    {'error': '无法加载影像数据'},
                    status=status.HTTP_500_INTERNAL_SERVER_ERROR
                )
            
            tile_data, info = large_image_renderer.get_tile(
                image_data, str(image.id),
                level, x, y,
                window_level, window_width
            )
            
            if tile_data is None:
                return Response(
                    {'error': '瓦片不存在'},
                    status=status.HTTP_404_NOT_FOUND
                )
            
            return self._image_to_response(tile_data, format)
            
        except Exception as e:
            return Response(
                {'error': f'获取瓦片失败: {str(e)}'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

    @action(detail=True, methods=['get'])
    def viewport(self, request, project_pk=None, pk=None):
        image = self.get_object()
        
        try:
            viewport_x = int(request.query_params.get('x', '0'))
            viewport_y = int(request.query_params.get('y', '0'))
            viewport_width = int(request.query_params.get('width', '512'))
            viewport_height = int(request.query_params.get('height', '512'))
            zoom = float(request.query_params.get('zoom', '1.0'))
        except (ValueError, TypeError):
            return Response(
                {'error': '无效的视口参数'},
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
            if image.default_window_level is not None and image.default_window_width is not None:
                window_level = image.default_window_level
                window_width = image.default_window_width
        
        try:
            image_data = self._load_image_data(image)
            if image_data is None:
                return Response(
                    {'error': '无法加载影像数据'},
                    status=status.HTTP_500_INTERNAL_SERVER_ERROR
                )
            
            result = large_image_renderer.get_viewport_tiles(
                image_data, str(image.id),
                viewport_x, viewport_y,
                viewport_width, viewport_height,
                zoom,
                window_level, window_width
            )
            
            tiles_info = []
            tile_base64_data = {}
            for tile in result['tiles']:
                tile_info = {
                    'x': tile['x'],
                    'y': tile['y'],
                    'level': tile['level'],
                    'tile_x': tile['tile_x'],
                    'tile_y': tile['tile_y'],
                    'scale': tile['scale'],
                }
                tiles_info.append(tile_info)
                
                tile_key = f"{tile['x']}_{tile['y']}_{tile['level']}"
                
                if len(tile['data'].shape) == 3 and tile['data'].shape[2] == 3:
                    tile_rgb = cv2.cvtColor(tile['data'], cv2.COLOR_BGR2RGB)
                elif len(tile['data'].shape) == 3 and tile['data'].shape[2] == 4:
                    tile_rgb = cv2.cvtColor(tile['data'], cv2.COLOR_BGRA2RGBA)
                else:
                    tile_rgb = tile['data']
                
                pil_tile = PILImage.fromarray(tile_rgb.astype('uint8'))
                buffer = BytesIO()
                pil_tile.save(buffer, format='PNG')
                buffer.seek(0)
                tile_base64 = base64.b64encode(buffer.getvalue()).decode('utf-8')
                tile_base64_data[tile_key] = tile_base64
            
            return Response({
                'image_id': str(image.id),
                'viewport': result['viewport'],
                'level': result['level'],
                'scale': result['scale'],
                'original_size': result['original_size'],
                'tiles_count': len(tiles_info),
                'tiles': tiles_info,
                'tile_data': tile_base64_data,
            })
            
        except Exception as e:
            return Response(
                {'error': f'视口渲染失败: {str(e)}'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

    @action(detail=True, methods=['post'])
    def clear_cache(self, request, project_pk=None, pk=None):
        image = self.get_object()
        
        tile_cache.clear(str(image.id))
        
        return Response({
            'image_id': str(image.id),
            'status': 'cleared',
            'message': '缓存已清除'
        })

    @action(detail=True, methods=['post'])
    def pregenerate_tiles(self, request, project_pk=None, pk=None):
        image = self.get_object()
        
        window_level = request.data.get('window_level')
        window_width = request.data.get('window_width')
        
        if window_level is None or window_width is None:
            if image.default_window_level is not None and image.default_window_width is not None:
                window_level = image.default_window_level
                window_width = image.default_window_width
        
        try:
            image_data = self._load_image_data(image)
            if image_data is None:
                return Response(
                    {'error': '无法加载影像数据'},
                    status=status.HTTP_500_INTERNAL_SERVER_ERROR
                )
            
            progress = {'generated': 0, 'total': 0}
            
            def progress_callback(generated, total):
                progress['generated'] = generated
                progress['total'] = total
            
            result = large_image_renderer.generate_all_tiles(
                image_data, str(image.id),
                window_level, window_width,
                progress_callback
            )
            
            return Response({
                'image_id': str(image.id),
                'status': 'completed',
                'num_levels': result['num_levels'],
                'total_tiles': result['total_tiles'],
            })
            
        except Exception as e:
            return Response(
                {'error': f'预生成瓦片失败: {str(e)}'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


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
