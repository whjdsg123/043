from rest_framework import serializers
from django.contrib.auth import get_user_model
from .models import (
    CollaborationSession,
    SessionParticipant,
    SessionParticipantRole,
    OperationLog,
    OperationType,
    CollaborationLock,
    CollaborationMessage,
    MessageType,
    SessionState,
)

User = get_user_model()


class UserSimpleSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ['id', 'email', 'first_name', 'last_name']


class CollaborationSessionSerializer(serializers.ModelSerializer):
    created_by_info = serializers.SerializerMethodField()
    participant_count = serializers.SerializerMethodField()
    active_participant_count = serializers.SerializerMethodField()
    project_name = serializers.CharField(source='project.name', read_only=True)
    image_name = serializers.CharField(source='image.name', read_only=True)

    class Meta:
        model = CollaborationSession
        fields = [
            'id', 'project', 'project_name', 'image', 'image_name',
            'name', 'description',
            'is_active', 'is_public',
            'max_participants', 'participant_count', 'active_participant_count',
            'session_type',
            'created_by', 'created_by_info',
            'started_at', 'ended_at', 'created_at', 'updated_at',
            'settings',
        ]
        read_only_fields = [
            'id', 'created_by', 'started_at', 'ended_at',
            'created_at', 'updated_at', 'participant_count', 'active_participant_count',
            'project_name', 'image_name', 'created_by_info',
        ]

    def get_created_by_info(self, obj):
        if not obj.created_by:
            return None
        return {
            'id': obj.created_by.id,
            'email': obj.created_by.email,
            'full_name': obj.created_by.get_full_name(),
        }

    def get_participant_count(self, obj):
        return obj.participants.count()

    def get_active_participant_count(self, obj):
        return obj.participant_records.filter(is_connected=True).count()


class CollaborationSessionCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = CollaborationSession
        fields = [
            'image', 'name', 'description',
            'is_public', 'max_participants',
            'session_type', 'settings',
        ]


class SessionParticipantSerializer(serializers.ModelSerializer):
    user_info = serializers.SerializerMethodField()
    role_display = serializers.CharField(source='get_role_display', read_only=True)

    class Meta:
        model = SessionParticipant
        fields = [
            'id', 'session', 'user', 'user_info',
            'role', 'role_display',
            'is_connected', 'last_ping',
            'joined_at', 'left_at',
            'cursor_position', 'color',
        ]
        read_only_fields = [
            'id', 'session', 'user', 'user_info', 'role_display',
            'is_connected', 'last_ping', 'joined_at', 'left_at',
        ]

    def get_user_info(self, obj):
        if not obj.user:
            return None
        return {
            'id': obj.user.id,
            'email': obj.user.email,
            'full_name': obj.user.get_full_name(),
        }


class OperationLogSerializer(serializers.ModelSerializer):
    user_info = serializers.SerializerMethodField()
    operation_type_display = serializers.CharField(source='get_operation_type_display', read_only=True)

    class Meta:
        model = OperationLog
        fields = [
            'id', 'session', 'participant',
            'user', 'user_info',
            'operation_type', 'operation_type_display',
            'target_type', 'target_id',
            'before_state', 'after_state',
            'metadata', 'sequence', 'timestamp',
            'is_applied', 'is_undo',
        ]
        read_only_fields = ['id', 'session', 'participant', 'user', 'user_info', 'timestamp', 'sequence']

    def get_user_info(self, obj):
        if not obj.user:
            return None
        return {
            'id': obj.user.id,
            'email': obj.user.email,
            'full_name': obj.user.get_full_name(),
        }


class CollaborationLockSerializer(serializers.ModelSerializer):
    holder_user = serializers.SerializerMethodField()

    class Meta:
        model = CollaborationLock
        fields = [
            'id', 'session',
            'target_type', 'target_id',
            'holder', 'holder_user',
            'acquired_at', 'expires_at',
            'metadata',
        ]
        read_only_fields = ['id', 'session', 'holder', 'holder_user', 'acquired_at']

    def get_holder_user(self, obj):
        if not obj.holder or not obj.holder.user:
            return None
        return {
            'id': obj.holder.user.id,
            'email': obj.holder.user.email,
            'full_name': obj.holder.user.get_full_name(),
        }


class CollaborationMessageSerializer(serializers.ModelSerializer):
    sender_info = serializers.SerializerMethodField()
    message_type_display = serializers.CharField(source='get_message_type_display', read_only=True)

    class Meta:
        model = CollaborationMessage
        fields = [
            'id', 'session',
            'sender', 'sender_info', 'user',
            'message_type', 'message_type_display',
            'content', 'mentioned_users',
            'attachments', 'is_read',
            'created_at',
        ]
        read_only_fields = [
            'id', 'session', 'sender', 'sender_info', 'user',
            'is_read', 'created_at', 'message_type_display',
        ]

    def get_sender_info(self, obj):
        if not obj.user:
            return None
        return {
            'id': obj.user.id,
            'email': obj.user.email,
            'full_name': obj.user.get_full_name(),
        }


class SessionStateSerializer(serializers.ModelSerializer):
    class Meta:
        model = SessionState
        fields = [
            'id', 'session',
            'annotations', 'tool_settings',
            'viewport', 'active_tool',
            'selected_annotations',
            'last_synced_at', 'updated_at',
        ]
        read_only_fields = ['id', 'session', 'last_synced_at', 'updated_at']


class WebSocketMessageSerializer(serializers.Serializer):
    type = serializers.CharField()
    payload = serializers.JSONField()
    timestamp = serializers.DateTimeField(read_only=True)


class CursorUpdateSerializer(serializers.Serializer):
    x = serializers.FloatField()
    y = serializers.FloatField()
    zoom = serializers.FloatField(required=False)
    tool = serializers.CharField(required=False)
    color = serializers.CharField(required=False)


class AnnotationOperationSerializer(serializers.Serializer):
    operation = serializers.ChoiceField(choices=['create', 'update', 'delete', 'move', 'resize', 'select'])
    annotation_id = serializers.CharField(required=False)
    annotation_data = serializers.JSONField(required=False)
    metadata = serializers.JSONField(default=dict)


class ViewportUpdateSerializer(serializers.Serializer):
    center_x = serializers.FloatField()
    center_y = serializers.FloatField()
    zoom = serializers.FloatField()
    rotation = serializers.FloatField(default=0)
    window_level = serializers.FloatField(required=False)
    window_width = serializers.FloatField(required=False)


class JoinSessionSerializer(serializers.Serializer):
    session_id = serializers.UUIDField()
    user_id = serializers.IntegerField()
    role = serializers.ChoiceField(
        choices=SessionParticipantRole.choices,
        default=SessionParticipantRole.EDITOR
    )
