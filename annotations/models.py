from django.db import models
from django.conf import settings
from django.utils.translation import gettext_lazy as _
import uuid
import json


class AnnotationType(models.TextChoices):
    RECTANGLE = 'rectangle', _('矩形')
    POLYGON = 'polygon', _('多边形')
    POINT = 'point', _('点标记')
    LINE = 'line', _('线段')
    ELLIPSE = 'ellipse', _('椭圆')
    FREEHAND = 'freehand', _('自由绘制')


class AnnotationStatus(models.TextChoices):
    DRAFT = 'draft', _('草稿')
    SUBMITTED = 'submitted', _('已提交')
    APPROVED = 'approved', _('已通过')
    REJECTED = 'rejected', _('已退回')
    NEEDS_REVIEW = 'needs_review', _('需重新审核')
    ARBITRATED = 'arbitrated', _('已仲裁')


class Annotation(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    image = models.ForeignKey(
        'images.Image',
        on_delete=models.CASCADE,
        related_name='annotations',
        verbose_name='所属影像'
    )
    project = models.ForeignKey(
        'projects.Project',
        on_delete=models.CASCADE,
        related_name='annotations',
        verbose_name='所属项目'
    )
    annotator = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='annotations',
        verbose_name='标注者'
    )
    label = models.ForeignKey(
        'projects.Label',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='annotations',
        verbose_name='标签'
    )
    
    type = models.CharField(
        max_length=20,
        choices=AnnotationType.choices,
        default=AnnotationType.RECTANGLE,
        verbose_name='标注类型'
    )
    status = models.CharField(
        max_length=20,
        choices=AnnotationStatus.choices,
        default=AnnotationStatus.DRAFT,
        verbose_name='标注状态'
    )
    
    coordinates = models.JSONField(verbose_name='坐标数据', help_text='JSON格式的坐标数据')
    attributes = models.JSONField(null=True, blank=True, verbose_name='属性数据', help_text='自定义属性')
    notes = models.TextField(blank=True, verbose_name='备注')
    
    version = models.IntegerField(default=1, verbose_name='版本号')
    parent_annotation = models.ForeignKey(
        'self',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='child_annotations',
        verbose_name='父标注'
    )
    
    is_quality_control = models.BooleanField(default=False, verbose_name='是否为质控标注')
    qc_match_score = models.FloatField(null=True, blank=True, verbose_name='质控匹配分数')
    
    window_level = models.FloatField(null=True, blank=True, verbose_name='标注时窗位')
    window_width = models.FloatField(null=True, blank=True, verbose_name='标注时窗宽')
    zoom_level = models.FloatField(null=True, blank=True, verbose_name='标注时缩放级别')
    
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    updated_at = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'annotations'
        verbose_name = '标注'
        verbose_name_plural = '标注管理'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['image']),
            models.Index(fields=['project']),
            models.Index(fields=['annotator']),
            models.Index(fields=['label']),
            models.Index(fields=['type']),
            models.Index(fields=['status']),
            models.Index(fields=['created_at']),
        ]

    def __str__(self):
        return f'{self.get_type_display()} - {self.image.name}'

    def get_type_display(self):
        return dict(AnnotationType.choices).get(self.type, self.type)

    def get_status_display(self):
        return dict(AnnotationStatus.choices).get(self.status, self.status)

    def create_new_version(self, new_annotator, new_coordinates=None, new_attributes=None, new_notes=None):
        new_annotation = Annotation.objects.create(
            image=self.image,
            project=self.project,
            annotator=new_annotator,
            label=self.label,
            type=self.type,
            status=AnnotationStatus.DRAFT,
            coordinates=new_coordinates or self.coordinates,
            attributes=new_attributes or self.attributes,
            notes=new_notes or self.notes,
            version=self.version + 1,
            parent_annotation=self,
            is_quality_control=self.is_quality_control,
        )
        return new_annotation


class AnnotationVersion(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    annotation = models.ForeignKey(
        Annotation,
        on_delete=models.CASCADE,
        related_name='versions',
        verbose_name='所属标注'
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='annotation_versions',
        verbose_name='修改者'
    )
    
    version_number = models.IntegerField(verbose_name='版本号')
    coordinates = models.JSONField(verbose_name='坐标数据')
    attributes = models.JSONField(null=True, blank=True, verbose_name='属性数据')
    notes = models.TextField(blank=True, verbose_name='备注')
    
    change_description = models.TextField(blank=True, verbose_name='修改描述')
    
    window_level = models.FloatField(null=True, blank=True, verbose_name='窗位')
    window_width = models.FloatField(null=True, blank=True, verbose_name='窗宽')
    zoom_level = models.FloatField(null=True, blank=True, verbose_name='缩放级别')
    
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')

    class Meta:
        db_table = 'annotation_versions'
        verbose_name = '标注版本'
        verbose_name_plural = '标注版本管理'
        ordering = ['-version_number']
        unique_together = ['annotation', 'version_number']
        indexes = [
            models.Index(fields=['annotation']),
            models.Index(fields=['version_number']),
        ]

    def __str__(self):
        return f'{self.annotation.id} v{self.version_number}'


class AnnotationReview(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    annotation = models.ForeignKey(
        Annotation,
        on_delete=models.CASCADE,
        related_name='reviews',
        verbose_name='所属标注'
    )
    reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='annotation_reviews',
        verbose_name='审核者'
    )
    
    status = models.CharField(
        max_length=20,
        choices=AnnotationStatus.choices,
        verbose_name='审核结果'
    )
    
    comment = models.TextField(blank=True, verbose_name='审核意见')
    suggested_coordinates = models.JSONField(null=True, blank=True, verbose_name='建议坐标')
    
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='审核时间')

    class Meta:
        db_table = 'annotation_reviews'
        verbose_name = '标注审核'
        verbose_name_plural = '标注审核管理'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['annotation']),
            models.Index(fields=['reviewer']),
            models.Index(fields=['status']),
        ]

    def __str__(self):
        return f'{self.annotation.id} - {self.get_status_display()}'


class Measurement(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    annotation = models.ForeignKey(
        Annotation,
        on_delete=models.CASCADE,
        related_name='measurements',
        null=True,
        blank=True,
        verbose_name='关联标注'
    )
    image = models.ForeignKey(
        'images.Image',
        on_delete=models.CASCADE,
        related_name='measurements',
        verbose_name='所属影像'
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='measurements',
        verbose_name='测量者'
    )
    
    type = models.CharField(
        max_length=20,
        choices=[
            ('distance', '距离'),
            ('angle', '角度'),
            ('area', '面积'),
            ('circle', '圆形'),
        ],
        verbose_name='测量类型'
    )
    
    coordinates = models.JSONField(verbose_name='坐标数据')
    value = models.FloatField(verbose_name='测量值')
    unit = models.CharField(max_length=20, default='pixel', verbose_name='单位')
    
    window_level = models.FloatField(null=True, blank=True, verbose_name='测量时窗位')
    window_width = models.FloatField(null=True, blank=True, verbose_name='测量时窗宽')
    
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')

    class Meta:
        db_table = 'measurements'
        verbose_name = '测量'
        verbose_name_plural = '测量管理'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['image']),
            models.Index(fields=['user']),
            models.Index(fields=['type']),
        ]

    def __str__(self):
        return f'{self.get_type_display()} - {self.value} {self.unit}'
