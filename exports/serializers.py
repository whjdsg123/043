from rest_framework import serializers
from django.contrib.auth import get_user_model
from .models import (
    Export,
    ExportStatus,
    ExportFormat,
)

User = get_user_model()


class ExportSerializer(serializers.ModelSerializer):
    creator_info = serializers.SerializerMethodField()
    project_name = serializers.CharField(source='project.name', read_only=True)
    format_display = serializers.CharField(source='get_format_display', read_only=True)
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    file_url = serializers.SerializerMethodField()
    progress = serializers.SerializerMethodField()

    class Meta:
        model = Export
        fields = [
            'id', 'project', 'project_name', 'creator', 'creator_info',
            'name', 'description',
            'format', 'format_display', 'status', 'status_display',
            'include_images', 'include_thumbnails',
            'export_settings', 'filters',
            'total_images', 'exported_images',
            'total_annotations', 'exported_annotations',
            'file', 'file_url', 'file_size',
            'error_message',
            'started_at', 'completed_at', 'created_at', 'updated_at', 'expires_at',
            'progress',
        ]
        read_only_fields = [
            'id', 'creator', 'creator_info', 'project_name',
            'format_display', 'status_display',
            'total_images', 'exported_images',
            'total_annotations', 'exported_annotations',
            'file', 'file_url', 'file_size',
            'error_message',
            'started_at', 'completed_at', 'created_at', 'updated_at', 'expires_at',
            'progress',
        ]

    def get_creator_info(self, obj):
        if not obj.creator:
            return None
        return {
            'id': obj.creator.id,
            'email': obj.creator.email,
            'full_name': obj.creator.get_full_name(),
        }

    def get_file_url(self, obj):
        if not obj.file:
            return None
        request = self.context.get('request')
        if request:
            return request.build_absolute_uri(obj.file.url)
        return obj.file.url

    def get_progress(self, obj):
        if obj.total_images == 0:
            return 0.0
        return round((obj.exported_images / obj.total_images) * 100, 2)


class ExportCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Export
        fields = [
            'name', 'description', 'format',
            'include_images', 'include_thumbnails',
            'export_settings', 'filters',
        ]

    def validate_format(self, value):
        if value not in dict(ExportFormat.choices):
            raise serializers.ValidationError('无效的导出格式')
        return value


class ExportFilterSerializer(serializers.Serializer):
    status = serializers.ListField(
        child=serializers.CharField(),
        required=False
    )
    image_ids = serializers.ListField(
        child=serializers.UUIDField(),
        required=False
    )
    labels = serializers.ListField(
        child=serializers.UUIDField(),
        required=False
    )
    exclude_quality_control = serializers.BooleanField(default=True)


class ExportSettingsSerializer(serializers.Serializer):
    include_images = serializers.BooleanField(default=False)
    include_thumbnails = serializers.BooleanField(default=True)
    export_empty_images = serializers.BooleanField(default=False)
    create_zip = serializers.BooleanField(default=True)
    use_absolute_paths = serializers.BooleanField(default=False)


class ExportProgressSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    status = serializers.CharField()
    total_images = serializers.IntegerField()
    exported_images = serializers.IntegerField()
    total_annotations = serializers.IntegerField()
    exported_annotations = serializers.IntegerField()
    progress = serializers.FloatField()
    error_message = serializers.CharField(allow_blank=True)
    started_at = serializers.DateTimeField(allow_null=True)
    completed_at = serializers.DateTimeField(allow_null=True)
    file_url = serializers.CharField(allow_null=True)
    file_size = serializers.IntegerField()


class ExportStatisticsSerializer(serializers.Serializer):
    total_exports = serializers.IntegerField()
    pending_exports = serializers.IntegerField()
    processing_exports = serializers.IntegerField()
    completed_exports = serializers.IntegerField()
    failed_exports = serializers.IntegerField()
    total_size_mb = serializers.FloatField()
