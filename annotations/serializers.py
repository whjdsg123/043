from rest_framework import serializers
from django.contrib.auth import get_user_model
from .models import (
    Annotation,
    AnnotationVersion,
    AnnotationReview,
    Measurement,
    AnnotationType,
    AnnotationStatus,
)
from projects.models import Label
from images.models import Image

User = get_user_model()


class AnnotationVersionSerializer(serializers.ModelSerializer):
    user_info = serializers.SerializerMethodField()

    class Meta:
        model = AnnotationVersion
        fields = [
            'id', 'annotation', 'user', 'user_info',
            'version_number', 'coordinates', 'attributes', 'notes',
            'change_description',
            'window_level', 'window_width', 'zoom_level',
            'created_at'
        ]
        read_only_fields = ['id', 'annotation', 'user', 'user_info', 'version_number', 'created_at']

    def get_user_info(self, obj):
        if not obj.user:
            return None
        return {
            'id': obj.user.id,
            'email': obj.user.email,
            'full_name': obj.user.get_full_name(),
        }


class AnnotationReviewSerializer(serializers.ModelSerializer):
    reviewer_info = serializers.SerializerMethodField()
    status_display = serializers.CharField(source='get_status_display', read_only=True)

    class Meta:
        model = AnnotationReview
        fields = [
            'id', 'annotation', 'reviewer', 'reviewer_info',
            'status', 'status_display', 'comment', 'suggested_coordinates',
            'created_at'
        ]
        read_only_fields = ['id', 'annotation', 'reviewer', 'reviewer_info', 'status_display', 'created_at']

    def get_reviewer_info(self, obj):
        if not obj.reviewer:
            return None
        return {
            'id': obj.reviewer.id,
            'email': obj.reviewer.email,
            'full_name': obj.reviewer.get_full_name(),
        }


class MeasurementSerializer(serializers.ModelSerializer):
    user_info = serializers.SerializerMethodField()
    type_display = serializers.CharField(source='get_type_display', read_only=True)

    class Meta:
        model = Measurement
        fields = [
            'id', 'annotation', 'image', 'user', 'user_info',
            'type', 'type_display', 'coordinates', 'value', 'unit',
            'window_level', 'window_width',
            'created_at'
        ]
        read_only_fields = ['id', 'annotation', 'image', 'user', 'user_info', 'type_display', 'created_at']

    def get_user_info(self, obj):
        if not obj.user:
            return None
        return {
            'id': obj.user.id,
            'email': obj.user.email,
            'full_name': obj.user.get_full_name(),
        }


class AnnotationSerializer(serializers.ModelSerializer):
    annotator_info = serializers.SerializerMethodField()
    label_info = serializers.SerializerMethodField()
    image_info = serializers.SerializerMethodField()
    type_display = serializers.CharField(source='get_type_display', read_only=True)
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    versions = AnnotationVersionSerializer(many=True, read_only=True)
    reviews = AnnotationReviewSerializer(many=True, read_only=True)
    measurements = MeasurementSerializer(many=True, read_only=True)

    class Meta:
        model = Annotation
        fields = [
            'id', 'image', 'image_info', 'project', 'annotator', 'annotator_info',
            'label', 'label_info', 'type', 'type_display', 'status', 'status_display',
            'coordinates', 'attributes', 'notes',
            'version', 'parent_annotation',
            'is_quality_control', 'qc_match_score',
            'window_level', 'window_width', 'zoom_level',
            'versions', 'reviews', 'measurements',
            'created_at', 'updated_at'
        ]
        read_only_fields = [
            'id', 'project', 'annotator', 'annotator_info', 'label_info', 'image_info',
            'type_display', 'status_display', 'version',
            'is_quality_control', 'qc_match_score',
            'created_at', 'updated_at'
        ]

    def get_annotator_info(self, obj):
        if not obj.annotator:
            return None
        return {
            'id': obj.annotator.id,
            'email': obj.annotator.email,
            'full_name': obj.annotator.get_full_name(),
        }

    def get_label_info(self, obj):
        if not obj.label:
            return None
        return {
            'id': str(obj.label.id),
            'name': obj.label.name,
            'color': obj.label.color,
        }

    def get_image_info(self, obj):
        return {
            'id': str(obj.image.id),
            'name': obj.image.name,
            'width': obj.image.width,
            'height': obj.image.height,
        }


class AnnotationCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Annotation
        fields = [
            'image', 'label', 'type', 'status',
            'coordinates', 'attributes', 'notes',
            'window_level', 'window_width', 'zoom_level'
        ]

    def validate_type(self, value):
        if value not in dict(AnnotationType.choices):
            raise serializers.ValidationError('无效的标注类型')
        return value

    def validate_coordinates(self, value):
        if not value:
            raise serializers.ValidationError('坐标数据不能为空')
        return value


class AnnotationUpdateSerializer(serializers.ModelSerializer):
    change_description = serializers.CharField(write_only=True, required=False, allow_blank=True)

    class Meta:
        model = Annotation
        fields = [
            'label', 'status', 'coordinates', 'attributes', 'notes',
            'window_level', 'window_width', 'zoom_level', 'change_description'
        ]


class AnnotationListSerializer(serializers.ModelSerializer):
    annotator_name = serializers.CharField(source='annotator.get_full_name', read_only=True, default='')
    label_name = serializers.CharField(source='label.name', read_only=True, default='')
    label_color = serializers.CharField(source='label.color', read_only=True, default='')
    type_display = serializers.CharField(source='get_type_display', read_only=True)
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    image_name = serializers.CharField(source='image.name', read_only=True)

    class Meta:
        model = Annotation
        fields = [
            'id', 'image', 'image_name', 'annotator_name',
            'label', 'label_name', 'label_color',
            'type', 'type_display', 'status', 'status_display',
            'version', 'is_quality_control', 'qc_match_score',
            'created_at', 'updated_at'
        ]
        read_only_fields = fields


class AnnotationReviewCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = AnnotationReview
        fields = ['status', 'comment', 'suggested_coordinates']

    def validate_status(self, value):
        allowed_statuses = [
            AnnotationStatus.APPROVED,
            AnnotationStatus.REJECTED,
            AnnotationStatus.NEEDS_REVIEW,
        ]
        if value not in allowed_statuses:
            raise serializers.ValidationError('无效的审核状态')
        return value


class MeasurementCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Measurement
        fields = [
            'annotation', 'type', 'coordinates', 'value', 'unit',
            'window_level', 'window_width'
        ]

    def validate_type(self, value):
        allowed_types = ['distance', 'angle', 'area', 'circle']
        if value not in allowed_types:
            raise serializers.ValidationError('无效的测量类型')
        return value
