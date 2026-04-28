from rest_framework import serializers
from django.contrib.auth import get_user_model
from .models import Image, ImageSeries, ImageTag, ImageFormat, ImageStatus
from projects.models import Project

User = get_user_model()


class ImageTagSerializer(serializers.ModelSerializer):
    class Meta:
        model = ImageTag
        fields = ['id', 'tag', 'created_at']
        read_only_fields = ['id', 'created_at']


class ImageListSerializer(serializers.ModelSerializer):
    format_display = serializers.CharField(source='get_format_display', read_only=True)
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    project_name = serializers.CharField(source='project.name', read_only=True)
    uploader_name = serializers.CharField(source='uploader.get_full_name', read_only=True, default='')
    thumbnail_url = serializers.SerializerMethodField()
    file_size_display = serializers.SerializerMethodField()

    class Meta:
        model = Image
        fields = [
            'id', 'name', 'original_filename', 'project_name',
            'format', 'format_display', 'status', 'status_display',
            'width', 'height', 'file_size_display', 'thumbnail_url',
            'is_quality_control', 'annotation_count', 'review_count',
            'uploader_name', 'created_at', 'updated_at'
        ]
        read_only_fields = fields

    def get_thumbnail_url(self, obj):
        if obj.thumbnail:
            return self.context['request'].build_absolute_uri(obj.thumbnail.url)
        return None

    def get_file_size_display(self, obj):
        if obj.file_size < 1024:
            return f'{obj.file_size} B'
        elif obj.file_size < 1024 * 1024:
            return f'{obj.file_size / 1024:.1f} KB'
        else:
            return f'{obj.file_size / (1024 * 1024):.1f} MB'


class ImageDetailSerializer(serializers.ModelSerializer):
    format_display = serializers.CharField(source='get_format_display', read_only=True)
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    uploader_info = serializers.SerializerMethodField()
    file_url = serializers.SerializerMethodField()
    thumbnail_url = serializers.SerializerMethodField()
    tags = ImageTagSerializer(many=True, read_only=True)

    class Meta:
        model = Image
        fields = [
            'id', 'project', 'name', 'original_filename',
            'format', 'format_display', 'status', 'status_display',
            'width', 'height', 'channels', 'file_size',
            'file_url', 'thumbnail_url',
            'dicom_metadata', 'default_window_level', 'default_window_width',
            'pixel_spacing_x', 'pixel_spacing_y',
            'is_quality_control', 'qc_annotation',
            'annotation_count', 'review_count',
            'uploader_info', 'tags',
            'created_at', 'updated_at'
        ]
        read_only_fields = fields

    def get_uploader_info(self, obj):
        if not obj.uploader:
            return None
        return {
            'id': obj.uploader.id,
            'email': obj.uploader.email,
            'full_name': obj.uploader.get_full_name(),
        }

    def get_file_url(self, obj):
        if obj.file:
            return self.context['request'].build_absolute_uri(obj.file.url)
        return None

    def get_thumbnail_url(self, obj):
        if obj.thumbnail:
            return self.context['request'].build_absolute_uri(obj.thumbnail.url)
        return None


class ImageUploadSerializer(serializers.Serializer):
    file = serializers.FileField()
    name = serializers.CharField(required=False, max_length=255)

    def validate_file(self, value):
        from .utils import validate_image_file
        valid, error = validate_image_file(value)
        if not valid:
            raise serializers.ValidationError(error)
        return value


class ImageUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Image
        fields = ['name', 'status']

    def validate_status(self, value):
        if value not in dict(ImageStatus.choices):
            raise serializers.ValidationError('无效的状态值')
        return value


class BatchUploadSerializer(serializers.Serializer):
    files = serializers.ListField(
        child=serializers.FileField(),
        min_length=1,
        max_length=100
    )


class ImageSeriesSerializer(serializers.ModelSerializer):
    project_name = serializers.CharField(source='project.name', read_only=True)

    class Meta:
        model = ImageSeries
        fields = [
            'id', 'project', 'project_name', 'series_uid', 'name', 'description',
            'modality', 'body_part', 'image_count', 'created_at', 'updated_at'
        ]
        read_only_fields = ['id', 'project_name', 'image_count', 'created_at', 'updated_at']


class ImageInfoSerializer(serializers.Serializer):
    filename = serializers.CharField()
    format = serializers.CharField()
    width = serializers.IntegerField()
    height = serializers.IntegerField()
    channels = serializers.IntegerField()
    file_size = serializers.IntegerField()
    has_dicom_metadata = serializers.BooleanField()


class QualityControlImageSerializer(serializers.ModelSerializer):
    class Meta:
        model = Image
        fields = [
            'id', 'name', 'is_quality_control', 'qc_annotation',
            'width', 'height', 'created_at'
        ]
        read_only_fields = ['id', 'width', 'height', 'created_at']
