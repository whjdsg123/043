from rest_framework import serializers
from django.contrib.auth import get_user_model
from .models import (
    Project,
    ProjectMember,
    Label,
    ProjectSetting,
    ProjectStatus,
    AnnotationType,
    ProjectRole,
)

User = get_user_model()


class LabelSerializer(serializers.ModelSerializer):
    children = serializers.SerializerMethodField()

    class Meta:
        model = Label
        fields = ['id', 'name', 'color', 'description', 'parent', 'sort_order', 'is_active', 'children']
        read_only_fields = ['id']

    def get_children(self, obj):
        if obj.children.exists():
            return LabelSerializer(obj.children.all(), many=True).data
        return []


class LabelCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Label
        fields = ['id', 'name', 'color', 'description', 'parent', 'sort_order', 'is_active']
        read_only_fields = ['id']


class ProjectSettingSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProjectSetting
        fields = [
            'default_window_level', 'default_window_width',
            'enable_measurement', 'measurement_unit',
            'pixel_spacing_x', 'pixel_spacing_y'
        ]


class ProjectMemberSerializer(serializers.ModelSerializer):
    user_info = serializers.SerializerMethodField()
    role_display = serializers.CharField(source='get_role_display', read_only=True)

    class Meta:
        model = ProjectMember
        fields = ['id', 'user', 'user_info', 'role', 'role_display', 'assigned_count', 'completed_count', 'accuracy_rate', 'joined_at', 'last_active_at']
        read_only_fields = ['id', 'user_info', 'role_display', 'assigned_count', 'completed_count', 'accuracy_rate', 'joined_at', 'last_active_at']

    def get_user_info(self, obj):
        user = obj.user
        return {
            'id': user.id,
            'email': user.email,
            'full_name': user.get_full_name(),
            'organization': user.organization,
            'avatar': user.avatar.url if user.avatar else None,
        }


class ProjectMemberCreateSerializer(serializers.Serializer):
    user_id = serializers.IntegerField()
    role = serializers.ChoiceField(choices=ProjectRole.choices)


class ProjectSerializer(serializers.ModelSerializer):
    creator_info = serializers.SerializerMethodField()
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    allowed_annotation_types_display = serializers.SerializerMethodField()
    progress = serializers.SerializerMethodField()

    class Meta:
        model = Project
        fields = [
            'id', 'name', 'description', 'creator', 'creator_info',
            'status', 'status_display', 'allowed_annotation_types', 'allowed_annotation_types_display',
            'enable_review', 'enable_quality_control', 'quality_control_ratio',
            'enable_arbitration', 'arbitration_threshold',
            'image_count', 'annotation_count', 'completed_count', 'progress',
            'created_at', 'updated_at', 'deadline'
        ]
        read_only_fields = ['id', 'creator', 'creator_info', 'status_display', 'allowed_annotation_types_display', 'image_count', 'annotation_count', 'completed_count', 'progress', 'created_at', 'updated_at']

    def get_creator_info(self, obj):
        creator = obj.creator
        return {
            'id': creator.id,
            'email': creator.email,
            'full_name': creator.get_full_name(),
            'organization': creator.organization,
        }

    def get_allowed_annotation_types_display(self, obj):
        type_dict = dict(AnnotationType.choices)
        return [{'value': t, 'label': type_dict.get(t, t)} for t in obj.allowed_annotation_types]

    def get_progress(self, obj):
        if obj.image_count == 0:
            return 0.0
        return round((obj.completed_count / obj.image_count) * 100, 2)


class ProjectCreateSerializer(serializers.ModelSerializer):
    settings = ProjectSettingSerializer(required=False)
    labels = LabelCreateSerializer(many=True, required=False)

    class Meta:
        model = Project
        fields = [
            'name', 'description', 'allowed_annotation_types',
            'enable_review', 'enable_quality_control', 'quality_control_ratio',
            'enable_arbitration', 'arbitration_threshold',
            'deadline', 'settings', 'labels'
        ]

    def create(self, validated_data):
        settings_data = validated_data.pop('settings', None)
        labels_data = validated_data.pop('labels', None)
        validated_data['creator'] = self.context['request'].user
        validated_data['status'] = ProjectStatus.DRAFT
        
        project = super().create(validated_data)
        
        if settings_data:
            ProjectSetting.objects.create(project=project, **settings_data)
        else:
            ProjectSetting.objects.create(project=project)
        
        if labels_data:
            for label_data in labels_data:
                Label.objects.create(project=project, **label_data)
        
        return project


class ProjectDetailSerializer(ProjectSerializer):
    members = ProjectMemberSerializer(source='projectmember_set', many=True, read_only=True)
    labels = LabelSerializer(source='label_set', many=True, read_only=True)
    settings = ProjectSettingSerializer(read_only=True)

    class Meta(ProjectSerializer.Meta):
        fields = ProjectSerializer.Meta.fields + ['members', 'labels', 'settings']


class ProjectUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Project
        fields = [
            'name', 'description', 'status', 'allowed_annotation_types',
            'enable_review', 'enable_quality_control', 'quality_control_ratio',
            'enable_arbitration', 'arbitration_threshold',
            'deadline'
        ]


class ProjectListSerializer(serializers.ModelSerializer):
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    creator_name = serializers.CharField(source='creator.get_full_name', read_only=True)
    progress = serializers.SerializerMethodField()

    class Meta:
        model = Project
        fields = [
            'id', 'name', 'description', 'status', 'status_display',
            'creator_name', 'image_count', 'completed_count', 'progress',
            'created_at', 'updated_at', 'deadline'
        ]

    def get_progress(self, obj):
        if obj.image_count == 0:
            return 0.0
        return round((obj.completed_count / obj.image_count) * 100, 2)
