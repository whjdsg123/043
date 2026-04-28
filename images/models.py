from django.db import models
from django.conf import settings
from django.utils.translation import gettext_lazy as _
import uuid
import os


def image_upload_path(instance, filename):
    ext = os.path.splitext(filename)[1].lower()
    new_filename = f"{instance.id}{ext}"
    return f"images/projects/{instance.project.id}/{new_filename}"


def thumbnail_upload_path(instance, filename):
    ext = os.path.splitext(filename)[1].lower()
    new_filename = f"thumb_{instance.id}{ext}"
    return f"images/projects/{instance.project.id}/thumbnails/{new_filename}"


class ImageFormat(models.TextChoices):
    DICOM = 'dicom', _('DICOM')
    JPEG = 'jpeg', _('JPEG')
    PNG = 'png', _('PNG')
    TIFF = 'tiff', _('TIFF')
    BMP = 'bmp', _('BMP')


class ImageStatus(models.TextChoices):
    PENDING = 'pending', _('待标注')
    ANNOTATING = 'annotating', _('标注中')
    REVIEWING = 'reviewing', _('审核中')
    COMPLETED = 'completed', _('已完成')
    REJECTED = 'rejected', _('已退回')
    ARBITRATING = 'arbitrating', _('仲裁中')


class Image(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(
        'projects.Project',
        on_delete=models.CASCADE,
        related_name='images',
        verbose_name='所属项目'
    )
    uploader = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='uploaded_images',
        verbose_name='上传者'
    )
    
    name = models.CharField(max_length=255, verbose_name='影像名称')
    original_filename = models.CharField(max_length=255, verbose_name='原始文件名')
    file = models.FileField(upload_to=image_upload_path, verbose_name='影像文件')
    thumbnail = models.ImageField(upload_to=thumbnail_upload_path, null=True, blank=True, verbose_name='缩略图')
    
    format = models.CharField(
        max_length=20,
        choices=ImageFormat.choices,
        default=ImageFormat.DICOM,
        verbose_name='影像格式'
    )
    status = models.CharField(
        max_length=20,
        choices=ImageStatus.choices,
        default=ImageStatus.PENDING,
        verbose_name='影像状态'
    )
    
    width = models.IntegerField(null=True, blank=True, verbose_name='宽度(像素)')
    height = models.IntegerField(null=True, blank=True, verbose_name='高度(像素)')
    channels = models.IntegerField(null=True, blank=True, verbose_name='通道数')
    file_size = models.BigIntegerField(default=0, verbose_name='文件大小(字节)')
    
    dicom_metadata = models.JSONField(null=True, blank=True, verbose_name='DICOM元数据')
    default_window_level = models.FloatField(null=True, blank=True, verbose_name='默认窗位')
    default_window_width = models.FloatField(null=True, blank=True, verbose_name='默认窗宽')
    
    pixel_spacing_x = models.FloatField(null=True, blank=True, verbose_name='X方向像素间距(mm)')
    pixel_spacing_y = models.FloatField(null=True, blank=True, verbose_name='Y方向像素间距(mm)')
    
    is_quality_control = models.BooleanField(default=False, verbose_name='是否为质控图')
    qc_annotation = models.JSONField(null=True, blank=True, verbose_name='质控图标准答案')
    
    annotation_count = models.IntegerField(default=0, verbose_name='标注数量')
    review_count = models.IntegerField(default=0, verbose_name='审核数量')
    
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='上传时间')
    updated_at = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'images'
        verbose_name = '影像'
        verbose_name_plural = '影像管理'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['project']),
            models.Index(fields=['status']),
            models.Index(fields=['format']),
            models.Index(fields=['is_quality_control']),
            models.Index(fields=['created_at']),
        ]

    def __str__(self):
        return self.name

    @property
    def file_size_mb(self):
        return round(self.file_size / (1024 * 1024), 2)

    def get_format_display(self):
        return dict(ImageFormat.choices).get(self.format, self.format)

    def get_status_display(self):
        return dict(ImageStatus.choices).get(self.status, self.status)


class ImageSeries(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(
        'projects.Project',
        on_delete=models.CASCADE,
        related_name='image_series',
        verbose_name='所属项目'
    )
    
    series_uid = models.CharField(max_length=255, unique=True, verbose_name='系列UID')
    name = models.CharField(max_length=255, verbose_name='系列名称')
    description = models.TextField(blank=True, verbose_name='系列描述')
    
    modality = models.CharField(max_length=50, null=True, blank=True, verbose_name='检查类型')
    body_part = models.CharField(max_length=100, null=True, blank=True, verbose_name='检查部位')
    
    image_count = models.IntegerField(default=0, verbose_name='影像数量')
    
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    updated_at = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'image_series'
        verbose_name = '影像系列'
        verbose_name_plural = '影像系列管理'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['project']),
            models.Index(fields=['series_uid']),
        ]

    def __str__(self):
        return self.name


class ImageTag(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    image = models.ForeignKey(
        Image,
        on_delete=models.CASCADE,
        related_name='tags',
        verbose_name='所属影像'
    )
    tag = models.CharField(max_length=100, verbose_name='标签')
    
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')

    class Meta:
        db_table = 'image_tags'
        verbose_name = '影像标签'
        verbose_name_plural = '影像标签管理'
        unique_together = ['image', 'tag']
        indexes = [
            models.Index(fields=['image']),
            models.Index(fields=['tag']),
        ]

    def __str__(self):
        return f'{self.image.name} - {self.tag}'
