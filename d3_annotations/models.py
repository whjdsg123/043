import uuid
from django.db import models
from django.conf import settings
from django.utils.translation import gettext_lazy as _
from django.utils import timezone


class VolumeType(models.TextChoices):
    CT = 'ct', _('CT')
    MRI = 'mri', _('MRI')
    PET = 'pet', _('PET')
    XRAY = 'xray', _('X-Ray')
    ULTRASOUND = 'ultrasound', _('超声')
    OTHER = 'other', _('其他')


class SliceOrientation(models.TextChoices):
    AXIAL = 'axial', _('轴位(横断面)')
    SAGITTAL = 'sagittal', _('矢状位')
    CORONAL = 'coronal', _('冠状位')
    OBLIQUE = 'oblique', _('斜位')


class Annotation3DType(models.TextChoices):
    POINT = 'point', _('点')
    LINE = 'line', _('线')
    POLYLINE = 'polyline', _('折线')
    PLANE = 'plane', _('平面')
    POLYGON = 'polygon', _('多边形')
    CUBE = 'cube', _('立方体/长方体')
    SPHERE = 'sphere', _('球体')
    CYLINDER = 'cylinder', _('圆柱体')
    ELLIPSOID = 'ellipsoid', _('椭球体')
    MESH = 'mesh', _('网格')
    SEGMENTATION = 'segmentation', _('分割掩膜')
    CONTOUR = 'contour', _('轮廓')


class VolumeData(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    
    project = models.ForeignKey(
        'projects.Project',
        on_delete=models.CASCADE,
        related_name='volumes',
        verbose_name='所属项目'
    )
    image = models.OneToOneField(
        'images.Image',
        on_delete=models.CASCADE,
        related_name='volume_data',
        null=True,
        blank=True,
        verbose_name='关联影像'
    )
    
    name = models.CharField(max_length=255, verbose_name='体积数据名称')
    description = models.TextField(blank=True, verbose_name='描述')
    
    volume_type = models.CharField(
        max_length=20,
        choices=VolumeType.choices,
        default=VolumeType.CT,
        verbose_name='影像类型'
    )
    
    width = models.IntegerField(verbose_name='宽度(X方向)')
    height = models.IntegerField(verbose_name='高度(Y方向)')
    depth = models.IntegerField(verbose_name='深度(Z方向/层数)')
    
    spacing_x = models.FloatField(default=1.0, verbose_name='X方向像素间距(mm)')
    spacing_y = models.FloatField(default=1.0, verbose_name='Y方向像素间距(mm)')
    spacing_z = models.FloatField(default=1.0, verbose_name='Z方向层间距(mm)')
    
    origin_x = models.FloatField(default=0.0, verbose_name='原点X坐标')
    origin_y = models.FloatField(default=0.0, verbose_name='原点Y坐标')
    origin_z = models.FloatField(default=0.0, verbose_name='原点Z坐标')
    
    direction = models.JSONField(
        default=dict,
        verbose_name='方向矩阵',
        help_text='[[dir_x.x, dir_x.y, dir_x.z], [dir_y.x, dir_y.y, dir_y.z], [dir_z.x, dir_z.y, dir_z.z]]'
    )
    
    bit_depth = models.IntegerField(default=16, verbose_name='位深度')
    min_value = models.FloatField(null=True, blank=True, verbose_name='最小像素值')
    max_value = models.FloatField(null=True, blank=True, verbose_name='最大像素值')
    
    default_window_level = models.FloatField(null=True, blank=True, verbose_name='默认窗位')
    default_window_width = models.FloatField(null=True, blank=True, verbose_name='默认窗宽')
    
    metadata = models.JSONField(
        default=dict,
        verbose_name='元数据'
    )
    
    is_indexed = models.BooleanField(default=False, verbose_name='是否已索引')
    is_preprocessed = models.BooleanField(default=False, verbose_name='是否已预处理')
    
    annotation_count = models.IntegerField(default=0, verbose_name='标注数量')
    
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='created_volumes',
        verbose_name='创建者'
    )
    
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    updated_at = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'volume_data'
        verbose_name = '体积数据'
        verbose_name_plural = '体积数据管理'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['project']),
            models.Index(fields=['volume_type']),
            models.Index(fields=['created_at']),
        ]

    def __str__(self):
        return self.name

    @property
    def total_voxels(self):
        return self.width * self.height * self.depth

    @property
    def size_mm(self):
        return {
            'x': self.width * self.spacing_x,
            'y': self.height * self.spacing_y,
            'z': self.depth * self.spacing_z,
        }

    def voxel_to_world(self, x, y, z):
        world_x = self.origin_x + x * self.spacing_x
        world_y = self.origin_y + y * self.spacing_y
        world_z = self.origin_z + z * self.spacing_z
        return world_x, world_y, world_z

    def world_to_voxel(self, x, y, z):
        voxel_x = (x - self.origin_x) / self.spacing_x
        voxel_y = (y - self.origin_y) / self.spacing_y
        voxel_z = (z - self.origin_z) / self.spacing_z
        return voxel_x, voxel_y, voxel_z


class Annotation3D(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    
    volume = models.ForeignKey(
        VolumeData,
        on_delete=models.CASCADE,
        related_name='annotations_3d',
        verbose_name='所属体积数据'
    )
    
    label = models.ForeignKey(
        'projects.Label',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='annotations_3d',
        verbose_name='标签'
    )
    
    name = models.CharField(max_length=255, blank=True, verbose_name='标注名称')
    description = models.TextField(blank=True, verbose_name='描述')
    
    annotation_type = models.CharField(
        max_length=30,
        choices=Annotation3DType.choices,
        default=Annotation3DType.SPHERE,
        verbose_name='标注类型'
    )
    
    coordinates = models.JSONField(
        default=dict,
        verbose_name='坐标数据',
        help_text='根据类型有不同结构'
    )
    
    center_x = models.FloatField(default=0.0, verbose_name='中心点X坐标(体素)')
    center_y = models.FloatField(default=0.0, verbose_name='中心点Y坐标(体素)')
    center_z = models.FloatField(default=0.0, verbose_name='中心点Z坐标(体素)')
    
    world_center_x = models.FloatField(default=0.0, verbose_name='世界坐标X')
    world_center_y = models.FloatField(default=0.0, verbose_name='世界坐标Y')
    world_center_z = models.FloatField(default=0.0, verbose_name='世界坐标Z')
    
    radius = models.FloatField(null=True, blank=True, verbose_name='半径(体素)')
    width = models.FloatField(null=True, blank=True, verbose_name='宽度(体素)')
    height = models.FloatField(null=True, blank=True, verbose_name='高度(体素)')
    depth = models.FloatField(null=True, blank=True, verbose_name='深度(体素)')
    
    color = models.CharField(
        max_length=7,
        default='#ff0000',
        verbose_name='显示颜色'
    )
    opacity = models.FloatField(default=0.8, verbose_name='透明度')
    
    attributes = models.JSONField(
        default=dict,
        verbose_name='附加属性'
    )
    
    is_verified = models.BooleanField(default=False, verbose_name='是否已验证')
    is_hidden = models.BooleanField(default=False, verbose_name='是否隐藏')
    is_locked = models.BooleanField(default=False, verbose_name='是否锁定')
    
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='created_annotations_3d',
        verbose_name='创建者'
    )
    modified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='modified_annotations_3d',
        verbose_name='最后修改者'
    )
    
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    updated_at = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'annotations_3d'
        verbose_name = '三维标注'
        verbose_name_plural = '三维标注管理'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['volume']),
            models.Index(fields=['annotation_type']),
            models.Index(fields=['label']),
            models.Index(fields=['center_x', 'center_y', 'center_z']),
            models.Index(fields=['created_at']),
        ]

    def __str__(self):
        return f'{self.get_annotation_type_display()} - {self.name or self.id}'

    def save(self, *args, **kwargs):
        if self.volume:
            wx, wy, wz = self.volume.voxel_to_world(
                self.center_x, self.center_y, self.center_z
            )
            self.world_center_x = wx
            self.world_center_y = wy
            self.world_center_z = wz
        
        super().save(*args, **kwargs)


class SliceAnnotation(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    
    volume = models.ForeignKey(
        VolumeData,
        on_delete=models.CASCADE,
        related_name='slice_annotations',
        verbose_name='所属体积数据'
    )
    annotation_3d = models.ForeignKey(
        Annotation3D,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='slice_annotations',
        verbose_name='关联三维标注'
    )
    
    orientation = models.CharField(
        max_length=20,
        choices=SliceOrientation.choices,
        default=SliceOrientation.AXIAL,
        verbose_name='切面方向'
    )
    slice_index = models.IntegerField(verbose_name='切片索引')
    
    annotation_type = models.CharField(
        max_length=50,
        verbose_name='标注类型'
    )
    
    coordinates = models.JSONField(
        default=dict,
        verbose_name='二维坐标数据'
    )
    
    label = models.ForeignKey(
        'projects.Label',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name='标签'
    )
    
    color = models.CharField(max_length=7, default='#ff0000', verbose_name='颜色')
    attributes = models.JSONField(default=dict, verbose_name='属性')
    
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='created_slice_annotations',
        verbose_name='创建者'
    )
    
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    updated_at = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'slice_annotations'
        verbose_name = '切片标注'
        verbose_name_plural = '切片标注管理'
        ordering = ['slice_index', 'created_at']
        indexes = [
            models.Index(fields=['volume']),
            models.Index(fields=['orientation', 'slice_index']),
            models.Index(fields=['annotation_3d']),
        ]
        unique_together = ['volume', 'orientation', 'slice_index', 'id']

    def __str__(self):
        return f'{self.get_orientation_display()} Slice {self.slice_index} - {self.annotation_type}'


class MPRConfig(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    
    volume = models.ForeignKey(
        VolumeData,
        on_delete=models.CASCADE,
        related_name='mpr_configs',
        verbose_name='所属体积数据'
    )
    
    name = models.CharField(max_length=255, verbose_name='配置名称')
    
    axial_position = models.FloatField(default=0.5, verbose_name='轴位位置比例(0-1)')
    sagittal_position = models.FloatField(default=0.5, verbose_name='矢状位位置比例(0-1)')
    coronal_position = models.FloatField(default=0.5, verbose_name='冠状位位置比例(0-1)')
    
    window_level = models.FloatField(null=True, blank=True, verbose_name='窗位')
    window_width = models.FloatField(null=True, blank=True, verbose_name='窗宽')
    
    zoom = models.FloatField(default=1.0, verbose_name='缩放比例')
    rotation = models.FloatField(default=0.0, verbose_name='旋转角度(度)')
    
    viewport = models.JSONField(
        default=dict,
        verbose_name='视口设置'
    )
    
    is_default = models.BooleanField(default=False, verbose_name='是否为默认配置')
    is_private = models.BooleanField(default=False, verbose_name='是否私有')
    
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='mpr_configs',
        verbose_name='创建者'
    )
    
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    updated_at = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'mpr_configs'
        verbose_name = 'MPR配置'
        verbose_name_plural = 'MPR配置管理'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['volume']),
            models.Index(fields=['created_by']),
            models.Index(fields=['is_default']),
        ]

    def __str__(self):
        return f'{self.name} - {self.volume.name}'


class VolumeMeasurement(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    
    volume = models.ForeignKey(
        VolumeData,
        on_delete=models.CASCADE,
        related_name='measurements',
        verbose_name='所属体积数据'
    )
    annotation_3d = models.ForeignKey(
        Annotation3D,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='measurements',
        verbose_name='关联标注'
    )
    
    name = models.CharField(max_length=255, blank=True, verbose_name='测量名称')
    
    measurement_type = models.CharField(
        max_length=30,
        verbose_name='测量类型',
        help_text='distance, angle, area, volume, diameter, circumference'
    )
    
    coordinates = models.JSONField(
        default=dict,
        verbose_name='测量坐标点'
    )
    
    value = models.FloatField(verbose_name='测量值')
    unit = models.CharField(max_length=20, default='mm', verbose_name='单位')
    
    voxel_value = models.FloatField(null=True, blank=True, verbose_name='体素值')
    world_value = models.FloatField(null=True, blank=True, verbose_name='世界坐标值')
    
    attributes = models.JSONField(
        default=dict,
        verbose_name='附加属性'
    )
    
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='volume_measurements',
        verbose_name='创建者'
    )
    
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    updated_at = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'volume_measurements'
        verbose_name = '体积测量'
        verbose_name_plural = '体积测量管理'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['volume']),
            models.Index(fields=['annotation_3d']),
            models.Index(fields=['measurement_type']),
        ]

    def __str__(self):
        return f'{self.measurement_type}: {self.value} {self.unit}'
