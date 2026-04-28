from rest_framework import serializers
from django.contrib.auth import get_user_model
from .models import (
    Task,
    TaskStatus,
    TaskType,
    TaskPriority,
    AssignmentStrategy,
    TaskAssignmentHistory,
    TaskStatusHistory,
    TaskComment,
    UserWorkload,
)

User = get_user_model()


class TaskAssignmentHistorySerializer(serializers.ModelSerializer):
    from_user_info = serializers.SerializerMethodField()
    to_user_info = serializers.SerializerMethodField()
    strategy_display = serializers.CharField(source='get_strategy_display', read_only=True)

    class Meta:
        model = TaskAssignmentHistory
        fields = [
            'id', 'task', 'from_user', 'from_user_info',
            'to_user', 'to_user_info', 'assigned_by',
            'reason', 'strategy', 'strategy_display', 'created_at'
        ]
        read_only_fields = fields

    def get_from_user_info(self, obj):
        if not obj.from_user:
            return None
        return {
            'id': obj.from_user.id,
            'email': obj.from_user.email,
            'full_name': obj.from_user.get_full_name(),
        }

    def get_to_user_info(self, obj):
        if not obj.to_user:
            return None
        return {
            'id': obj.to_user.id,
            'email': obj.to_user.email,
            'full_name': obj.to_user.get_full_name(),
        }


class TaskStatusHistorySerializer(serializers.ModelSerializer):
    from_status_display = serializers.SerializerMethodField()
    to_status_display = serializers.CharField(source='get_to_status_display', read_only=True)
    changed_by_info = serializers.SerializerMethodField()

    class Meta:
        model = TaskStatusHistory
        fields = [
            'id', 'task', 'from_status', 'from_status_display',
            'to_status', 'to_status_display', 'changed_by', 'changed_by_info',
            'comment', 'created_at'
        ]
        read_only_fields = fields

    def get_from_status_display(self, obj):
        if obj.from_status:
            return dict(TaskStatus.choices).get(obj.from_status, obj.from_status)
        return None

    def get_changed_by_info(self, obj):
        if not obj.changed_by:
            return None
        return {
            'id': obj.changed_by.id,
            'email': obj.changed_by.email,
            'full_name': obj.changed_by.get_full_name(),
        }


class TaskCommentSerializer(serializers.ModelSerializer):
    user_info = serializers.SerializerMethodField()

    class Meta:
        model = TaskComment
        fields = [
            'id', 'task', 'user', 'user_info',
            'content', 'is_internal', 'created_at', 'updated_at'
        ]
        read_only_fields = ['id', 'task', 'user', 'user_info', 'created_at', 'updated_at']

    def get_user_info(self, obj):
        if not obj.user:
            return None
        return {
            'id': obj.user.id,
            'email': obj.user.email,
            'full_name': obj.user.get_full_name(),
        }


class TaskSerializer(serializers.ModelSerializer):
    assignee_info = serializers.SerializerMethodField()
    created_by_info = serializers.SerializerMethodField()
    image_info = serializers.SerializerMethodField()
    type_display = serializers.CharField(source='get_type_display', read_only=True)
    priority_display = serializers.CharField(source='get_priority_display', read_only=True)
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    assignment_strategy_display = serializers.CharField(source='get_assignment_strategy_display', read_only=True)
    
    assignment_history = TaskAssignmentHistorySerializer(many=True, read_only=True)
    status_history = TaskStatusHistorySerializer(many=True, read_only=True)
    comments = TaskCommentSerializer(many=True, read_only=True)

    class Meta:
        model = Task
        fields = [
            'id', 'project', 'image', 'image_info',
            'type', 'type_display', 'priority', 'priority_display',
            'status', 'status_display',
            'assignee', 'assignee_info', 'created_by', 'created_by_info',
            'assignment_strategy', 'assignment_strategy_display',
            'title', 'description', 'instructions',
            'required_annotation_types', 'min_annotations', 'max_annotations',
            'estimated_duration',
            'started_at', 'completed_at', 'due_date',
            'progress', 'annotation_count',
            'created_at', 'updated_at', 'parent_task',
            'assignment_history', 'status_history', 'comments',
        ]
        read_only_fields = [
            'id', 'created_by', 'created_by_info', 'assignee_info', 'image_info',
            'type_display', 'priority_display', 'status_display',
            'assignment_strategy_display',
            'progress', 'annotation_count',
            'started_at', 'completed_at',
            'created_at', 'updated_at',
            'assignment_history', 'status_history', 'comments',
        ]

    def get_assignee_info(self, obj):
        if not obj.assignee:
            return None
        return {
            'id': obj.assignee.id,
            'email': obj.assignee.email,
            'full_name': obj.assignee.get_full_name(),
            'avatar': obj.assignee.avatar.url if obj.assignee.avatar else None,
        }

    def get_created_by_info(self, obj):
        if not obj.created_by:
            return None
        return {
            'id': obj.created_by.id,
            'email': obj.created_by.email,
            'full_name': obj.created_by.get_full_name(),
        }

    def get_image_info(self, obj):
        if not obj.image:
            return None
        return {
            'id': str(obj.image.id),
            'name': obj.image.name,
            'width': obj.image.width,
            'height': obj.image.height,
            'format': obj.image.format,
            'thumbnail': self.context['request'].build_absolute_uri(obj.image.thumbnail.url) if obj.image.thumbnail else None,
        }


class TaskCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Task
        fields = [
            'image', 'type', 'priority', 'assignee',
            'title', 'description', 'instructions',
            'required_annotation_types', 'min_annotations', 'max_annotations',
            'estimated_duration', 'due_date',
        ]

    def validate(self, data):
        if data.get('min_annotations') and data.get('max_annotations'):
            if data['min_annotations'] > data['max_annotations']:
                raise serializers.ValidationError('最少标注数量不能大于最多标注数量')
        return data


class TaskUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Task
        fields = [
            'title', 'description', 'instructions',
            'priority', 'due_date',
            'required_annotation_types', 'min_annotations', 'max_annotations',
            'estimated_duration',
        ]


class TaskListSerializer(serializers.ModelSerializer):
    assignee_info = serializers.SerializerMethodField()
    image_name = serializers.CharField(source='image.name', read_only=True)
    type_display = serializers.CharField(source='get_type_display', read_only=True)
    priority_display = serializers.CharField(source='get_priority_display', read_only=True)
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    is_overdue = serializers.SerializerMethodField()

    class Meta:
        model = Task
        fields = [
            'id', 'image', 'image_name',
            'type', 'type_display', 'priority', 'priority_display',
            'status', 'status_display',
            'assignee', 'assignee_info',
            'title', 'progress', 'annotation_count',
            'min_annotations', 'max_annotations',
            'due_date', 'is_overdue',
            'created_at', 'updated_at',
        ]
        read_only_fields = fields

    def get_assignee_info(self, obj):
        if not obj.assignee:
            return None
        return {
            'id': obj.assignee.id,
            'full_name': obj.assignee.get_full_name(),
        }

    def get_is_overdue(self, obj):
        from django.utils import timezone
        if obj.due_date and obj.status not in [TaskStatus.COMPLETED, TaskStatus.APPROVED, TaskStatus.CANCELLED]:
            return timezone.now() > obj.due_date
        return False


class TaskReassignSerializer(serializers.Serializer):
    user_id = serializers.IntegerField()
    reason = serializers.CharField(required=False, allow_blank=True)


class TaskStartSerializer(serializers.Serializer):
    pass


class TaskPauseSerializer(serializers.Serializer):
    reason = serializers.CharField(required=False, allow_blank=True)


class TaskCompleteSerializer(serializers.Serializer):
    comment = serializers.CharField(required=False, allow_blank=True)


class TaskCommentCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = TaskComment
        fields = ['content', 'is_internal']


class UserWorkloadSerializer(serializers.ModelSerializer):
    user_info = serializers.SerializerMethodField()

    class Meta:
        model = UserWorkload
        fields = [
            'id', 'user', 'user_info',
            'total_assigned', 'total_completed', 'total_approved', 'total_rejected',
            'current_pending', 'current_in_progress',
            'average_annotation_time', 'average_review_time',
            'accuracy_rate', 'efficiency_score',
            'last_work_at', 'updated_at',
        ]
        read_only_fields = fields

    def get_user_info(self, obj):
        return {
            'id': obj.user.id,
            'email': obj.user.email,
            'full_name': obj.user.get_full_name(),
        }


class BatchAssignSerializer(serializers.Serializer):
    strategy = serializers.ChoiceField(choices=AssignmentStrategy.choices, default=AssignmentStrategy.LOAD_BALANCE)
    task_type = serializers.ChoiceField(choices=TaskType.choices, required=False)
    task_ids = serializers.ListField(
        child=serializers.UUIDField(),
        required=False
    )


class ProgressSummarySerializer(serializers.Serializer):
    total_tasks = serializers.IntegerField()
    completed_tasks = serializers.IntegerField()
    approved_tasks = serializers.IntegerField()
    in_progress_tasks = serializers.IntegerField()
    pending_tasks = serializers.IntegerField()
    overall_progress = serializers.FloatField()
    completion_rate = serializers.FloatField()
    approval_rate = serializers.FloatField()
