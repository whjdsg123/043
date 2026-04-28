from rest_framework import serializers
from django.contrib.auth import get_user_model
from .models import AuditLog, AuditLogAction, AuditLogCategory

User = get_user_model()


class AuditLogSerializer(serializers.ModelSerializer):
    user_info = serializers.SerializerMethodField()
    action_display = serializers.CharField(source='get_action_display', read_only=True)
    category_display = serializers.CharField(source='get_category_display', read_only=True)
    project_name = serializers.CharField(source='project.name', read_only=True, default='')
    image_name = serializers.CharField(source='image.name', read_only=True, default='')

    class Meta:
        model = AuditLog
        fields = [
            'id',
            'user', 'user_info',
            'action', 'action_display',
            'category', 'category_display',
            'description', 'details',
            'project', 'project_name',
            'image', 'image_name',
            'annotation',
            'ip_address', 'user_agent', 'endpoint', 'request_method',
            'success', 'error_message',
            'created_at',
        ]
        read_only_fields = fields

    def get_user_info(self, obj):
        if not obj.user:
            return None
        return {
            'id': obj.user.id,
            'email': obj.user.email,
            'full_name': obj.user.get_full_name(),
        }


class AuditLogFilterSerializer(serializers.Serializer):
    user_id = serializers.IntegerField(required=False)
    action = serializers.ChoiceField(choices=AuditLogAction.choices, required=False)
    category = serializers.ChoiceField(choices=AuditLogCategory.choices, required=False)
    project_id = serializers.UUIDField(required=False)
    image_id = serializers.UUIDField(required=False)
    success = serializers.BooleanField(required=False)
    start_date = serializers.DateTimeField(required=False)
    end_date = serializers.DateTimeField(required=False)
    ip_address = serializers.IPAddressField(required=False)


class AuditLogStatsSerializer(serializers.Serializer):
    total_count = serializers.IntegerField()
    success_count = serializers.IntegerField()
    failure_count = serializers.IntegerField()
    by_category = serializers.DictField()
    by_action = serializers.DictField()
    by_user = serializers.ListField()
    recent_activities = serializers.ListField()


class AuditLogExportSerializer(serializers.Serializer):
    format = serializers.ChoiceField(choices=['csv', 'json', 'excel'], default='csv')
    user_id = serializers.IntegerField(required=False)
    action = serializers.ChoiceField(choices=AuditLogAction.choices, required=False)
    category = serializers.ChoiceField(choices=AuditLogCategory.choices, required=False)
    start_date = serializers.DateTimeField(required=False)
    end_date = serializers.DateTimeField(required=False)
