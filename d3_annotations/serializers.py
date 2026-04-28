from rest_framework import serializers
from django.contrib.auth import get_user_model
from .models import (
    VolumeData,
    Annotation3D,
    Annotation3DType,
    SliceAnnotation,
    SliceOrientation,
    MPRConfig,
    VolumeMeasurement,
    VolumeType,
)

User = get_user_model()


class VolumeDataSerializer(serializers.ModelSerializer):
    project_name = serializers.CharField(source='project.name', read_only=True)
    created_by_info = serializers.SerializerMethodField()
    volume_type_display = serializers.CharField(source='get_volume_type_display', read_only=True)
    total_voxels = serializers.SerializerMethodField()
    size_mm = serializers.SerializerMethodField()

    class Meta:
        model = VolumeData
        fields = [
            'id', 'project', 'project_name', 'image',
            'name', 'description',
            'volume_type', 'volume_type_display',
            'width', 'height', 'depth',
            'spacing_x', 'spacing_y', 'spacing_z',
            'origin_x', 'origin_y', 'origin_z',
            'direction',
            'bit_depth', 'min_value', 'max_value',
            'default_window_level', 'default_window_width',
            'metadata',
            'is_indexed', 'is_preprocessed',
            'annotation_count',
            'created_by', 'created_by_info',
            'created_at', 'updated_at',
            'total_voxels', 'size_mm',
        ]
        read_only_fields = [
            'id', 'project_name', 'volume_type_display',
            'is_indexed', 'is_preprocessed', 'annotation_count',
            'created_by', 'created_by_info',
            'created_at', 'updated_at',
            'total_voxels', 'size_mm',
        ]

    def get_created_by_info(self, obj):
        if not obj.created_by:
            return None
        return {
            'id': obj.created_by.id,
            'email': obj.created_by.email,
            'full_name': obj.created_by.get_full_name(),
        }

    def get_total_voxels(self, obj):
        return obj.total_voxels

    def get_size_mm(self, obj):
        return obj.size_mm


class Annotation3DSerializer(serializers.ModelSerializer):
    volume_name = serializers.CharField(source='volume.name', read_only=True)
    label_name = serializers.CharField(source='label.name', read_only=True)
    annotation_type_display = serializers.CharField(source='get_annotation_type_display', read_only=True)
    created_by_info = serializers.SerializerMethodField()
    modified_by_info = serializers.SerializerMethodField()

    class Meta:
        model = Annotation3D
        fields = [
            'id', 'volume', 'volume_name',
            'label', 'label_name',
            'name', 'description',
            'annotation_type', 'annotation_type_display',
            'coordinates',
            'center_x', 'center_y', 'center_z',
            'world_center_x', 'world_center_y', 'world_center_z',
            'radius', 'width', 'height', 'depth',
            'color', 'opacity',
            'attributes',
            'is_verified', 'is_hidden', 'is_locked',
            'created_by', 'created_by_info',
            'modified_by', 'modified_by_info',
            'created_at', 'updated_at',
        ]
        read_only_fields = [
            'id', 'volume_name', 'label_name',
            'annotation_type_display',
            'world_center_x', 'world_center_y', 'world_center_z',
            'created_by', 'created_by_info',
            'modified_by', 'modified_by_info',
            'created_at', 'updated_at',
        ]

    def get_created_by_info(self, obj):
        if not obj.created_by:
            return None
        return {
            'id': obj.created_by.id,
            'email': obj.created_by.email,
            'full_name': obj.created_by.get_full_name(),
        }

    def get_modified_by_info(self, obj):
        if not obj.modified_by:
            return None
        return {
            'id': obj.modified_by.id,
            'email': obj.modified_by.email,
            'full_name': obj.modified_by.get_full_name(),
        }


class Annotation3DCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Annotation3D
        fields = [
            'label', 'name', 'description',
            'annotation_type', 'coordinates',
            'center_x', 'center_y', 'center_z',
            'radius', 'width', 'height', 'depth',
            'color', 'opacity',
            'attributes',
        ]


class SliceAnnotationSerializer(serializers.ModelSerializer):
    volume_name = serializers.CharField(source='volume.name', read_only=True)
    orientation_display = serializers.CharField(source='get_orientation_display', read_only=True)
    label_name = serializers.CharField(source='label.name', read_only=True)
    created_by_info = serializers.SerializerMethodField()

    class Meta:
        model = SliceAnnotation
        fields = [
            'id', 'volume', 'volume_name', 'annotation_3d',
            'orientation', 'orientation_display',
            'slice_index', 'annotation_type',
            'coordinates',
            'label', 'label_name',
            'color', 'attributes',
            'created_by', 'created_by_info',
            'created_at', 'updated_at',
        ]
        read_only_fields = [
            'id', 'volume_name', 'orientation_display', 'label_name',
            'created_by', 'created_by_info',
            'created_at', 'updated_at',
        ]

    def get_created_by_info(self, obj):
        if not obj.created_by:
            return None
        return {
            'id': obj.created_by.id,
            'email': obj.created_by.email,
            'full_name': obj.created_by.get_full_name(),
        }


class MPRConfigSerializer(serializers.ModelSerializer):
    volume_name = serializers.CharField(source='volume.name', read_only=True)
    created_by_info = serializers.SerializerMethodField()

    class Meta:
        model = MPRConfig
        fields = [
            'id', 'volume', 'volume_name',
            'name',
            'axial_position', 'sagittal_position', 'coronal_position',
            'window_level', 'window_width',
            'zoom', 'rotation',
            'viewport',
            'is_default', 'is_private',
            'created_by', 'created_by_info',
            'created_at', 'updated_at',
        ]
        read_only_fields = [
            'id', 'volume_name',
            'created_by', 'created_by_info',
            'created_at', 'updated_at',
        ]

    def get_created_by_info(self, obj):
        if not obj.created_by:
            return None
        return {
            'id': obj.created_by.id,
            'email': obj.created_by.email,
            'full_name': obj.created_by.get_full_name(),
        }


class VolumeMeasurementSerializer(serializers.ModelSerializer):
    volume_name = serializers.CharField(source='volume.name', read_only=True)
    created_by_info = serializers.SerializerMethodField()

    class Meta:
        model = VolumeMeasurement
        fields = [
            'id', 'volume', 'volume_name', 'annotation_3d',
            'name', 'measurement_type',
            'coordinates',
            'value', 'unit',
            'voxel_value', 'world_value',
            'attributes',
            'created_by', 'created_by_info',
            'created_at', 'updated_at',
        ]
        read_only_fields = [
            'id', 'volume_name',
            'created_by', 'created_by_info',
            'created_at', 'updated_at',
        ]

    def get_created_by_info(self, obj):
        if not obj.created_by:
            return None
        return {
            'id': obj.created_by.id,
            'email': obj.created_by.email,
            'full_name': obj.created_by.get_full_name(),
        }


class VolumeStatisticsSerializer(serializers.Serializer):
    total_volumes = serializers.IntegerField()
    total_annotations = serializers.IntegerField()
    total_measurements = serializers.IntegerField()
    by_type = serializers.DictField(child=serializers.IntegerField())


class SliceRenderSerializer(serializers.Serializer):
    orientation = serializers.ChoiceField(
        choices=SliceOrientation.choices,
        default=SliceOrientation.AXIAL
    )
    slice_index = serializers.IntegerField()
    window_level = serializers.FloatField(required=False)
    window_width = serializers.FloatField(required=False)
    zoom = serializers.FloatField(default=1.0)
    rotation = serializers.FloatField(default=0.0)


class VolumeRenderSerializer(serializers.Serializer):
    render_mode = serializers.ChoiceField(
        choices=['mip', 'minip', 'average', 'vr'],
        default='mip'
    )
    window_level = serializers.FloatField(required=False)
    window_width = serializers.FloatField(required=False)
    threshold_min = serializers.FloatField(required=False)
    threshold_max = serializers.FloatField(required=False)
    rotation_x = serializers.FloatField(default=0.0)
    rotation_y = serializers.FloatField(default=0.0)
    rotation_z = serializers.FloatField(default=0.0)
    zoom = serializers.FloatField(default=1.0)
    show_annotations = serializers.BooleanField(default=True)


class CoordinateConvertSerializer(serializers.Serializer):
    x = serializers.FloatField()
    y = serializers.FloatField()
    z = serializers.FloatField()
    direction = serializers.ChoiceField(
        choices=['voxel_to_world', 'world_to_voxel'],
        default='voxel_to_world'
    )
