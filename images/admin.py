from django.contrib import admin
from django.utils.html import format_html
from .models import Image, ImageSeries, ImageTag


class ImageTagInline(admin.TabularInline):
    model = ImageTag
    extra = 0
    fields = ['tag', 'created_at']
    readonly_fields = ['created_at']


@admin.register(Image)
class ImageAdmin(admin.ModelAdmin):
    list_display = [
        'name', 'project', 'format', 'status', 'width_height', 
        'file_size_mb', 'is_quality_control', 'uploader', 'created_at'
    ]
    list_filter = ['status', 'format', 'is_quality_control', 'created_at']
    search_fields = ['name', 'original_filename', 'project__name']
    readonly_fields = [
        'id', 'width', 'height', 'channels', 'file_size', 
        'created_at', 'updated_at', 'dicom_metadata', 'thumbnail_preview'
    ]
    fieldsets = (
        (None, {'fields': ('id', 'project', 'uploader', 'name', 'original_filename', 'file', 'thumbnail_preview')}),
        ('属性', {'fields': ('format', 'status', 'width', 'height', 'channels', 'file_size')}),
        ('DICOM信息', {'fields': ('dicom_metadata', 'default_window_level', 'default_window_width', 'pixel_spacing_x', 'pixel_spacing_y')}),
        ('质控', {'fields': ('is_quality_control', 'qc_annotation')}),
        ('统计', {'fields': ('annotation_count', 'review_count')}),
        ('时间', {'fields': ('created_at', 'updated_at')}),
    )
    raw_id_fields = ['project', 'uploader']
    date_hierarchy = 'created_at'
    inlines = [ImageTagInline]

    def width_height(self, obj):
        if obj.width and obj.height:
            return f'{obj.width} x {obj.height}'
        return '-'
    width_height.short_description = '分辨率'

    def thumbnail_preview(self, obj):
        if obj.thumbnail:
            return format_html(
                '<img src="{}" style="max-width: 200px; max-height: 200px;" />',
                obj.thumbnail.url
            )
        return '-'
    thumbnail_preview.short_description = '缩略图预览'


@admin.register(ImageSeries)
class ImageSeriesAdmin(admin.ModelAdmin):
    list_display = ['name', 'project', 'series_uid', 'modality', 'body_part', 'image_count', 'created_at']
    list_filter = ['modality', 'body_part', 'created_at']
    search_fields = ['name', 'series_uid', 'description']
    readonly_fields = ['id', 'created_at', 'updated_at']
    raw_id_fields = ['project']
    date_hierarchy = 'created_at'


@admin.register(ImageTag)
class ImageTagAdmin(admin.ModelAdmin):
    list_display = ['image', 'tag', 'created_at']
    list_filter = ['tag', 'created_at']
    search_fields = ['tag', 'image__name']
    readonly_fields = ['created_at']
    raw_id_fields = ['image']
    date_hierarchy = 'created_at'
