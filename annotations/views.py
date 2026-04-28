from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action
from rest_framework.response import Response
from django.shortcuts import get_object_or_404
from django.db import transaction
from django.db.models import Q

from .models import (
    Annotation,
    AnnotationVersion,
    AnnotationReview,
    Measurement,
    AnnotationStatus,
)
from .serializers import (
    AnnotationSerializer,
    AnnotationCreateSerializer,
    AnnotationUpdateSerializer,
    AnnotationListSerializer,
    AnnotationVersionSerializer,
    AnnotationReviewSerializer,
    AnnotationReviewCreateSerializer,
    MeasurementSerializer,
    MeasurementCreateSerializer,
)
from .permissions import (
    IsAnnotatorOrReviewer,
    IsAnnotationOwner,
    CanReviewAnnotation,
    CanCreateAnnotation,
    CanEditAnnotation,
    CanViewAnnotation,
    IsMeasurementOwner,
)
from images.models import Image
from projects.models import Project


class AnnotationViewSet(viewsets.ModelViewSet):
    queryset = Annotation.objects.select_related(
        'image', 'project', 'annotator', 'label', 'parent_annotation'
    ).prefetch_related('versions', 'reviews', 'measurements')
    permission_classes = [permissions.IsAuthenticated]

    def get_serializer_class(self):
        if self.action == 'list':
            return AnnotationListSerializer
        elif self.action == 'retrieve':
            return AnnotationSerializer
        elif self.action == 'create':
            return AnnotationCreateSerializer
        elif self.action in ['update', 'partial_update']:
            return AnnotationUpdateSerializer
        return AnnotationSerializer

    def get_permissions(self):
        if self.action in ['list', 'retrieve', 'versions', 'reviews']:
            return [CanViewAnnotation()]
        elif self.action == 'create':
            return [CanCreateAnnotation()]
        elif self.action in ['update', 'partial_update', 'destroy']:
            return [CanEditAnnotation()]
        elif self.action in ['submit', 'review', 'approve', 'reject']:
            return [CanReviewAnnotation()]
        return [permissions.IsAuthenticated()]

    def get_queryset(self):
        queryset = super().get_queryset()
        
        image_id = self.kwargs.get('image_pk')
        if image_id:
            queryset = queryset.filter(image_id=image_id)
        
        project_id = self.kwargs.get('project_pk')
        if project_id:
            queryset = queryset.filter(project_id=project_id)
        
        status = self.request.query_params.get('status')
        if status:
            queryset = queryset.filter(status=status)
        
        annotator_id = self.request.query_params.get('annotator')
        if annotator_id:
            queryset = queryset.filter(annotator_id=annotator_id)
        
        label_id = self.request.query_params.get('label')
        if label_id:
            queryset = queryset.filter(label_id=label_id)
        
        annotation_type = self.request.query_params.get('type')
        if annotation_type:
            queryset = queryset.filter(type=annotation_type)
        
        is_qc = self.request.query_params.get('is_quality_control')
        if is_qc is not None:
            queryset = queryset.filter(is_quality_control=is_qc.lower() == 'true')
        
        return queryset.order_by('-created_at')

    @transaction.atomic
    def create(self, request, image_pk=None, project_pk=None):
        image = get_object_or_404(Image, pk=image_pk)
        project = image.project
        
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        annotation = Annotation.objects.create(
            image=image,
            project=project,
            annotator=request.user,
            label=serializer.validated_data.get('label'),
            type=serializer.validated_data.get('type'),
            status=serializer.validated_data.get('status', AnnotationStatus.DRAFT),
            coordinates=serializer.validated_data.get('coordinates'),
            attributes=serializer.validated_data.get('attributes'),
            notes=serializer.validated_data.get('notes', ''),
            window_level=serializer.validated_data.get('window_level'),
            window_width=serializer.validated_data.get('window_width'),
            zoom_level=serializer.validated_data.get('zoom_level'),
        )
        
        AnnotationVersion.objects.create(
            annotation=annotation,
            user=request.user,
            version_number=1,
            coordinates=annotation.coordinates,
            attributes=annotation.attributes,
            notes=annotation.notes,
            window_level=annotation.window_level,
            window_width=annotation.window_width,
            zoom_level=annotation.zoom_level,
            change_description='初始版本',
        )
        
        image.annotation_count += 1
        image.save()
        
        project.annotation_count += 1
        project.save()
        
        return Response(
            AnnotationSerializer(annotation, context={'request': request}).data,
            status=status.HTTP_201_CREATED
        )

    @transaction.atomic
    def update(self, request, *args, **kwargs):
        partial = kwargs.pop('partial', False)
        instance = self.get_object()
        serializer = self.get_serializer(instance, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        
        old_coordinates = instance.coordinates
        old_attributes = instance.attributes
        old_notes = instance.notes
        
        new_version = instance.version + 1
        change_description = serializer.validated_data.pop('change_description', '更新标注')
        
        self.perform_update(serializer)
        instance.version = new_version
        instance.save()
        
        AnnotationVersion.objects.create(
            annotation=instance,
            user=request.user,
            version_number=new_version,
            coordinates=instance.coordinates,
            attributes=instance.attributes,
            notes=instance.notes,
            window_level=instance.window_level,
            window_width=instance.window_width,
            zoom_level=instance.zoom_level,
            change_description=change_description,
        )
        
        return Response(AnnotationSerializer(instance, context={'request': request}).data)

    @transaction.atomic
    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        image = instance.image
        project = instance.project
        
        self.perform_destroy(instance)
        
        if image.annotation_count > 0:
            image.annotation_count -= 1
            image.save()
        
        if project.annotation_count > 0:
            project.annotation_count -= 1
            project.save()
        
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=['post'])
    def submit(self, request, pk=None):
        annotation = self.get_object()
        annotation.status = AnnotationStatus.SUBMITTED
        annotation.save()
        return Response({'status': annotation.status, 'message': '标注已提交'})

    @action(detail=True, methods=['post'])
    def review(self, request, pk=None):
        annotation = self.get_object()
        
        serializer = AnnotationReviewCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        review = AnnotationReview.objects.create(
            annotation=annotation,
            reviewer=request.user,
            status=serializer.validated_data['status'],
            comment=serializer.validated_data.get('comment', ''),
            suggested_coordinates=serializer.validated_data.get('suggested_coordinates'),
        )
        
        annotation.status = review.status
        annotation.save()
        
        return Response(AnnotationReviewSerializer(review, context={'request': request}).data)

    @action(detail=True, methods=['get'])
    def versions(self, request, pk=None):
        annotation = self.get_object()
        versions = annotation.versions.all().order_by('-version_number')
        serializer = AnnotationVersionSerializer(versions, many=True, context={'request': request})
        return Response(serializer.data)

    @action(detail=True, methods=['get'])
    def reviews(self, request, pk=None):
        annotation = self.get_object()
        reviews = annotation.reviews.all().order_by('-created_at')
        serializer = AnnotationReviewSerializer(reviews, many=True, context={'request': request})
        return Response(serializer.data)

    @action(detail=False, methods=['get'])
    def stats(self, request, image_pk=None, project_pk=None):
        queryset = self.get_queryset()
        
        if image_pk:
            image = get_object_or_404(Image, pk=image_pk)
            queryset = queryset.filter(image=image)
        
        if project_pk:
            project = get_object_or_404(Project, pk=project_pk)
            queryset = queryset.filter(project=project)
        
        stats = {
            'total': queryset.count(),
            'by_status': {},
            'by_type': {},
        }
        
        for status_value, status_label in AnnotationStatus.choices:
            count = queryset.filter(status=status_value).count()
            if count > 0:
                stats['by_status'][status_value] = {
                    'label': status_label,
                    'count': count
                }
        
        from .models import AnnotationType
        for type_value, type_label in AnnotationType.choices:
            count = queryset.filter(type=type_value).count()
            if count > 0:
                stats['by_type'][type_value] = {
                    'label': type_label,
                    'count': count
                }
        
        return Response(stats)


class MeasurementViewSet(viewsets.ModelViewSet):
    serializer_class = MeasurementSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        queryset = Measurement.objects.select_related('annotation', 'image', 'user')
        
        image_id = self.kwargs.get('image_pk')
        if image_id:
            queryset = queryset.filter(image_id=image_id)
        
        annotation_id = self.kwargs.get('annotation_pk')
        if annotation_id:
            queryset = queryset.filter(annotation_id=annotation_id)
        
        return queryset.order_by('-created_at')

    def get_permissions(self):
        if self.action in ['list', 'retrieve']:
            return [permissions.IsAuthenticated()]
        return [IsMeasurementOwner()]

    def get_serializer_class(self):
        if self.action == 'create':
            return MeasurementCreateSerializer
        return MeasurementSerializer

    @transaction.atomic
    def create(self, request, image_pk=None, annotation_pk=None):
        image = get_object_or_404(Image, pk=image_pk)
        
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        measurement = Measurement.objects.create(
            annotation=serializer.validated_data.get('annotation'),
            image=image,
            user=request.user,
            type=serializer.validated_data['type'],
            coordinates=serializer.validated_data['coordinates'],
            value=serializer.validated_data['value'],
            unit=serializer.validated_data.get('unit', 'pixel'),
            window_level=serializer.validated_data.get('window_level'),
            window_width=serializer.validated_data.get('window_width'),
        )
        
        return Response(
            MeasurementSerializer(measurement, context={'request': request}).data,
            status=status.HTTP_201_CREATED
        )
