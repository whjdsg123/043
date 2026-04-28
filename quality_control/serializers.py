from rest_framework import serializers
from django.contrib.auth import get_user_model
from .models import (
    QCPool,
    QCImage,
    QCAssignment,
    QCStatistics,
    QCEvaluationHistory,
)
from annotations.models import AnnotationType

User = get_user_model()


class QCPoolSerializer(serializers.ModelSerializer):
    owner_info = serializers.SerializerMethodField()
    qc_image_count = serializers.SerializerMethodField()

    class Meta:
        model = QCPool
        fields = [
            'id', 'name', 'description', 'owner', 'owner_info',
            'is_public', 'is_active', 'qc_image_count',
            'created_at', 'updated_at',
        ]
        read_only_fields = ['id', 'owner', 'owner_info', 'qc_image_count', 'created_at', 'updated_at']

    def get_owner_info(self, obj):
        if not obj.owner:
            return None
        return {
            'id': obj.owner.id,
            'email': obj.owner.email,
            'full_name': obj.owner.get_full_name(),
        }

    def get_qc_image_count(self, obj):
        return obj.qc_images.filter(is_active=True).count()


class QCImageSerializer(serializers.ModelSerializer):
    qc_pool_info = serializers.SerializerMethodField()
    image_info = serializers.SerializerMethodField()
    difficulty_display = serializers.SerializerMethodField()

    class Meta:
        model = QCImage
        fields = [
            'id', 'qc_pool', 'qc_pool_info', 'image', 'image_info',
            'name', 'description', 'standard_annotations',
            'difficulty', 'difficulty_display',
            'tolerance_threshold', 'tags', 'usage_count',
            'is_active', 'created_at', 'updated_at',
        ]
        read_only_fields = ['id', 'qc_pool_info', 'image_info', 'difficulty_display', 'usage_count', 'created_at', 'updated_at']

    def get_qc_pool_info(self, obj):
        return {
            'id': str(obj.qc_pool.id),
            'name': obj.qc_pool.name,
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
        }

    def get_difficulty_display(self, obj):
        return dict(QCImage._meta.get_field('difficulty').choices).get(obj.difficulty, obj.difficulty)


class QCImageCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = QCImage
        fields = [
            'qc_pool', 'image', 'name', 'description',
            'standard_annotations', 'difficulty', 'tolerance_threshold',
            'tags', 'is_active',
        ]

    def validate_standard_annotations(self, value):
        if not value:
            raise serializers.ValidationError('标准标注不能为空')
        return value


class QCAssignmentSerializer(serializers.ModelSerializer):
    qc_image_info = serializers.SerializerMethodField()
    task_info = serializers.SerializerMethodField()
    assignee_info = serializers.SerializerMethodField()

    class Meta:
        model = QCAssignment
        fields = [
            'id', 'qc_image', 'qc_image_info', 'task', 'task_info',
            'project', 'assignee', 'assignee_info',
            'is_evaluated', 'passed', 'match_score',
            'user_annotation', 'evaluation_details',
            'assigned_at', 'evaluated_at',
        ]
        read_only_fields = ['id', 'qc_image_info', 'task_info', 'assignee_info', 'project', 'assigned_at']

    def get_qc_image_info(self, obj):
        return {
            'id': str(obj.qc_image.id),
            'name': obj.qc_image.name,
            'difficulty': obj.qc_image.difficulty,
            'tolerance_threshold': obj.qc_image.tolerance_threshold,
        }

    def get_task_info(self, obj):
        if not obj.task:
            return None
        return {
            'id': str(obj.task.id),
            'title': obj.task.title,
            'status': obj.task.status,
        }

    def get_assignee_info(self, obj):
        if not obj.assignee:
            return None
        return {
            'id': obj.assignee.id,
            'email': obj.assignee.email,
            'full_name': obj.assignee.get_full_name(),
        }


class QCEvaluationHistorySerializer(serializers.ModelSerializer):
    evaluator_info = serializers.SerializerMethodField()

    class Meta:
        model = QCEvaluationHistory
        fields = [
            'id', 'qc_assignment', 'evaluator', 'evaluator_info',
            'match_score', 'passed', 'annotation_comparison',
            'comments', 'created_at',
        ]
        read_only_fields = ['id', 'evaluator_info', 'created_at']

    def get_evaluator_info(self, obj):
        if not obj.evaluator:
            return None
        return {
            'id': obj.evaluator.id,
            'email': obj.evaluator.email,
            'full_name': obj.evaluator.get_full_name(),
        }


class QCStatisticsSerializer(serializers.ModelSerializer):
    user_info = serializers.SerializerMethodField()
    project_name = serializers.CharField(source='project.name', read_only=True, default='')
    pass_rate = serializers.SerializerMethodField()

    class Meta:
        model = QCStatistics
        fields = [
            'id', 'user', 'user_info', 'project', 'project_name',
            'total_qc_tasks', 'passed_qc_tasks', 'failed_qc_tasks',
            'average_score', 'best_score', 'worst_score',
            'pass_rate', 'by_difficulty',
            'last_qc_at', 'updated_at',
        ]
        read_only_fields = fields

    def get_user_info(self, obj):
        return {
            'id': obj.user.id,
            'email': obj.user.email,
            'full_name': obj.user.get_full_name(),
        }

    def get_pass_rate(self, obj):
        if obj.total_qc_tasks == 0:
            return 0.0
        return round(obj.passed_qc_tasks / obj.total_qc_tasks * 100, 2)


class QCEvaluateSerializer(serializers.Serializer):
    user_annotations = serializers.ListField(
        child=serializers.JSONField(),
        required=True
    )
    comments = serializers.CharField(required=False, allow_blank=True)


class QCInsertionSerializer(serializers.Serializer):
    ratio = serializers.FloatField(required=False, min_value=0.0, max_value=1.0)
    count = serializers.IntegerField(required=False, min_value=0)
    qc_pool_ids = serializers.ListField(
        child=serializers.UUIDField(),
        required=False
    )


class QCReportSummarySerializer(serializers.Serializer):
    total = serializers.IntegerField()
    passed = serializers.IntegerField()
    failed = serializers.IntegerField()
    pass_rate = serializers.FloatField()
    average_score = serializers.FloatField()


class QCUserRankingSerializer(serializers.Serializer):
    rank = serializers.IntegerField()
    user_id = serializers.IntegerField()
    user_name = serializers.CharField()
    total_tasks = serializers.IntegerField()
    passed = serializers.IntegerField()
    failed = serializers.IntegerField()
    average_score = serializers.FloatField()
    pass_rate = serializers.FloatField()
