from django.contrib import admin
from .models import Annotation, AnnotationVersion, AnnotationReview, Measurement


class AnnotationVersionInline(admin.TabularInline):
    model = AnnotationVersion
    extra = 0
    fields = ['version_number', 'user', 'change_description', 'created_at']
    readonly_fields = ['created_at']


class AnnotationReviewInline(admin.TabularInline):
    model = AnnotationReview
    extra = 0
    fields = ['reviewer', 'status', 'comment', 'created_at']
    readonly_fields = ['created_at']


@admin.register(Annotation)
class AnnotationAdmin(admin.ModelAdmin):
    list_display = [
        'id', 'image', 'annotator', 'label', 'type', 'status', 
        'version', 'is_quality_control', 'created_at'
    ]
    list_filter = ['type', 'status', 'is_quality_control', 'created_at']
    search_fields = ['image__name', 'annotator__email', 'label__name', 'notes']
    readonly_fields = ['id', 'created_at', 'updated_at']
    fieldsets = (
        (None, {'fields': ('id', 'image', 'project', 'annotator', 'label')}),
        ('标注信息', {'fields': ('type', 'status', 'coordinates', 'attributes', 'notes')}),
        ('版本信息', {'fields': ('version', 'parent_annotation')}),
        ('质控信息', {'fields': ('is_quality_control', 'qc_match_score')}),
        ('视图信息', {'fields': ('window_level', 'window_width', 'zoom_level')}),
        ('时间', {'fields': ('created_at', 'updated_at')}),
    )
    raw_id_fields = ['image', 'project', 'annotator', 'label', 'parent_annotation']
    date_hierarchy = 'created_at'
    inlines = [AnnotationVersionInline, AnnotationReviewInline]


@admin.register(AnnotationVersion)
class AnnotationVersionAdmin(admin.ModelAdmin):
    list_display = ['annotation', 'version_number', 'user', 'change_description', 'created_at']
    list_filter = ['version_number', 'created_at']
    search_fields = ['annotation__id', 'change_description', 'user__email']
    readonly_fields = ['created_at']
    raw_id_fields = ['annotation', 'user']
    date_hierarchy = 'created_at'


@admin.register(AnnotationReview)
class AnnotationReviewAdmin(admin.ModelAdmin):
    list_display = ['annotation', 'reviewer', 'status', 'created_at']
    list_filter = ['status', 'created_at']
    search_fields = ['annotation__id', 'reviewer__email', 'comment']
    readonly_fields = ['created_at']
    raw_id_fields = ['annotation', 'reviewer']
    date_hierarchy = 'created_at'


@admin.register(Measurement)
class MeasurementAdmin(admin.ModelAdmin):
    list_display = ['image', 'user', 'type', 'value', 'unit', 'created_at']
    list_filter = ['type', 'unit', 'created_at']
    search_fields = ['image__name', 'user__email']
    readonly_fields = ['created_at']
    raw_id_fields = ['annotation', 'image', 'user']
    date_hierarchy = 'created_at'
