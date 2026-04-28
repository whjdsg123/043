from rest_framework import permissions
from projects.models import ProjectRole


class IsAnnotatorOrReviewer(permissions.BasePermission):
    def has_permission(self, request, view):
        return request.user.is_authenticated and (
            request.user.is_admin or
            request.user.is_annotator or
            request.user.is_reviewer
        )


class IsAnnotationOwner(permissions.BasePermission):
    def has_object_permission(self, request, view, obj):
        if request.user.is_admin:
            return True
        return obj.annotator == request.user


class CanReviewAnnotation(permissions.BasePermission):
    def has_object_permission(self, request, view, obj):
        if request.user.is_admin:
            return True
        if obj.project.creator == request.user:
            return True
        try:
            member = obj.project.members.get(user=request.user)
            return member.role == ProjectRole.REVIEWER
        except Exception:
            return False


class CanCreateAnnotation(permissions.BasePermission):
    def has_permission(self, request, view):
        if not request.user.is_authenticated:
            return False
        if request.user.is_admin:
            return True
        return request.user.is_annotator


class CanEditAnnotation(permissions.BasePermission):
    def has_object_permission(self, request, view, obj):
        if request.user.is_admin:
            return True
        if obj.annotator == request.user:
            return True
        if obj.project.creator == request.user:
            return True
        return False


class CanViewAnnotation(permissions.BasePermission):
    def has_object_permission(self, request, view, obj):
        if not request.user.is_authenticated:
            return False
        if request.user.is_admin:
            return True
        if obj.project.creator == request.user:
            return True
        if obj.annotator == request.user:
            return True
        return obj.project.members.filter(user=request.user).exists()


class IsMeasurementOwner(permissions.BasePermission):
    def has_object_permission(self, request, view, obj):
        if request.user.is_admin:
            return True
        return obj.user == request.user
