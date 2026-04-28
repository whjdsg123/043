from rest_framework import permissions
from .models import ProjectRole


class IsProjectCreatorOrAdmin(permissions.BasePermission):
    def has_object_permission(self, request, view, obj):
        return request.user.is_authenticated and (
            request.user.is_admin or
            obj.creator == request.user
        )


class IsProjectMember(permissions.BasePermission):
    def has_object_permission(self, request, view, obj):
        if not request.user.is_authenticated:
            return False
        if request.user.is_admin or obj.creator == request.user:
            return True
        return obj.members.filter(user=request.user).exists()


class IsProjectAnnotator(permissions.BasePermission):
    def has_object_permission(self, request, view, obj):
        if not request.user.is_authenticated:
            return False
        if request.user.is_admin or obj.creator == request.user:
            return True
        try:
            member = obj.members.get(user=request.user)
            return member.role == ProjectRole.ANNOTATOR
        except Exception:
            return False


class IsProjectReviewer(permissions.BasePermission):
    def has_object_permission(self, request, view, obj):
        if not request.user.is_authenticated:
            return False
        if request.user.is_admin or obj.creator == request.user:
            return True
        try:
            member = obj.members.get(user=request.user)
            return member.role == ProjectRole.REVIEWER
        except Exception:
            return False


class CanManageProject(permissions.BasePermission):
    def has_permission(self, request, view):
        return request.user.is_authenticated and (
            request.user.is_admin or request.user.is_project_creator
        )

    def has_object_permission(self, request, view, obj):
        return request.user.is_authenticated and (
            request.user.is_admin or
            obj.creator == request.user
        )


class CanViewProject(permissions.BasePermission):
    def has_object_permission(self, request, view, obj):
        if not request.user.is_authenticated:
            return False
        if request.user.is_admin:
            return True
        if obj.creator == request.user:
            return True
        return obj.members.filter(user=request.user).exists()
