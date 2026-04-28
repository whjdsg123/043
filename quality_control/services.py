import random
import math
from decimal import Decimal, ROUND_HALF_UP
from django.db import transaction
from django.db.models import Count
from django.utils import timezone

from .models import (
    QCImage,
    QCAssignment,
    QCStatistics,
    QCPool,
    QCEvaluationHistory,
)
from tasks.models import Task, TaskType, TaskStatus, TaskPriority
from images.models import Image
from projects.models import Project
from annotations.models import Annotation


class QCInsertionService:
    def __init__(self, project):
        self.project = project
        self.ratio = project.quality_control_ratio if hasattr(project, 'quality_control_ratio') else 0.1

    def get_available_qc_images(self):
        return QCImage.objects.filter(
            is_active=True,
            qc_pool__is_active=True
        ).select_related('image', 'qc_pool')

    def select_qc_images(self, count):
        available = list(self.get_available_qc_images())
        if not available:
            return []
        
        if len(available) <= count:
            return available
        
        weighted = []
        for qc_img in available:
            weight = 1.0 / (qc_img.usage_count + 1)
            weighted.append((qc_img, weight))
        
        total_weight = sum(w for _, w in weighted)
        selected = []
        
        for _ in range(count):
            rand_val = random.random() * total_weight
            cumulative = 0
            for i, (qc_img, weight) in enumerate(weighted):
                cumulative += weight
                if cumulative >= rand_val:
                    selected.append(qc_img)
                    total_weight -= weight
                    weighted.pop(i)
                    break
        
        return selected

    def calculate_qc_count(self, total_images):
        qc_count = int(math.ceil(total_images * self.ratio))
        
        min_qc = 1 if total_images > 0 else 0
        max_qc = total_images
        
        qc_count = max(min_qc, min(qc_count, max_qc))
        
        return qc_count

    @transaction.atomic
    def insert_qc_images_into_task_queue(self, tasks):
        if not self.project.enable_quality_control:
            return []
        
        total_tasks = len(tasks)
        if total_tasks == 0:
            return []
        
        qc_count = self.calculate_qc_count(total_tasks)
        if qc_count == 0:
            return []
        
        qc_images = self.select_qc_images(qc_count)
        if not qc_images:
            return []
        
        inserted = []
        
        insert_positions = sorted(random.sample(range(total_tasks + len(qc_images)), len(qc_images)))
        
        for i, qc_img in enumerate(qc_images):
            insert_at = insert_positions[i]
            
            task = Task.objects.create(
                project=self.project,
                image=qc_img.image,
                type=TaskType.QUALITY_CONTROL,
                priority=TaskPriority.MEDIUM,
                title=f'质控任务: {qc_img.name}',
                description='这是一个质控考核任务，请认真完成',
                instructions=qc_img.description or '请按照要求完成标注',
                required_annotation_types=[],
                min_annotations=1,
            )
            
            QCAssignment.objects.create(
                qc_image=qc_img,
                task=task,
                project=self.project,
            )
            
            qc_img.usage_count += 1
            qc_img.save()
            
            inserted.append({
                'task_id': str(task.id),
                'qc_image_id': str(qc_img.id),
                'qc_image_name': qc_img.name,
                'insert_position': insert_at,
            })
        
        return inserted

    @transaction.atomic
    def insert_qc_for_image_batch(self, images):
        if not self.project.enable_quality_control:
            return []
        
        image_ids = [img.id for img in images]
        
        qc_count = self.calculate_qc_count(len(image_ids))
        if qc_count == 0:
            return []
        
        qc_images = self.select_qc_images(qc_count)
        if not qc_images:
            return []
        
        inserted = []
        
        for qc_img in qc_images:
            task = Task.objects.create(
                project=self.project,
                image=qc_img.image,
                type=TaskType.QUALITY_CONTROL,
                priority=TaskPriority.MEDIUM,
                title=f'质控任务: {qc_img.name}',
                description='这是一个质控考核任务，请认真完成',
                instructions=qc_img.description or '请按照要求完成标注',
                required_annotation_types=[],
                min_annotations=1,
            )
            
            QCAssignment.objects.create(
                qc_image=qc_img,
                task=task,
                project=self.project,
            )
            
            qc_img.usage_count += 1
            qc_img.save()
            
            inserted.append({
                'task_id': str(task.id),
                'qc_image_id': str(qc_img.id),
                'qc_image_name': qc_img.name,
            })
        
        return inserted


class QCEvaluationService:
    IOU_THRESHOLD = 0.5
    POINT_DISTANCE_THRESHOLD = 10

    def __init__(self, qc_assignment):
        self.qc_assignment = qc_assignment
        self.qc_image = qc_assignment.qc_image
        self.standard_annotations = self.qc_image.standard_annotations

    def calculate_iou(self, box1, box2):
        x1 = max(box1['x'], box2['x'])
        y1 = max(box1['y'], box2['y'])
        x2 = min(box1['x'] + box1['width'], box2['x'] + box2['width'])
        y2 = min(box1['y'] + box1['height'], box2['y'] + box2['height'])
        
        if x2 < x1 or y2 < y1:
            return 0.0
        
        intersection = (x2 - x1) * (y2 - y1)
        area1 = box1['width'] * box1['height']
        area2 = box2['width'] * box2['height']
        union = area1 + area2 - intersection
        
        if union == 0:
            return 0.0
        
        return intersection / union

    def calculate_polygon_iou(self, poly1, poly2):
        return 0.5

    def calculate_point_distance(self, p1, p2):
        dx = p1['x'] - p2['x']
        dy = p1['y'] - p2['y']
        return math.sqrt(dx * dx + dy * dy)

    def match_annotations(self, user_annotations):
        standard = self.standard_annotations
        
        if not isinstance(standard, list):
            standard = [standard]
        
        if not isinstance(user_annotations, list):
            user_annotations = [user_annotations]
        
        matches = []
        unmatched_standard = []
        unmatched_user = list(user_annotations)
        
        for std_ann in standard:
            best_match = None
            best_score = 0
            
            std_type = std_ann.get('type', 'rectangle')
            
            for i, user_ann in enumerate(unmatched_user):
                user_type = user_ann.get('type', 'rectangle')
                
                if std_type != user_type:
                    continue
                
                score = 0
                match_details = {}
                
                if std_type == 'rectangle':
                    std_coords = std_ann.get('coordinates', {})
                    user_coords = user_ann.get('coordinates', {})
                    
                    if std_coords and user_coords:
                        score = self.calculate_iou(std_coords, user_coords)
                        match_details = {'iou': score}
                
                elif std_type == 'point':
                    std_coords = std_ann.get('coordinates', {})
                    user_coords = user_ann.get('coordinates', {})
                    
                    if std_coords and user_coords:
                        distance = self.calculate_point_distance(std_coords, user_coords)
                        score = max(0, 1 - distance / self.POINT_DISTANCE_THRESHOLD)
                        match_details = {'distance': distance, 'score': score}
                
                elif std_type == 'polygon':
                    score = self.calculate_polygon_iou(
                        std_ann.get('coordinates', []),
                        user_ann.get('coordinates', [])
                    )
                    match_details = {'polygon_iou': score}
                
                if score > best_score:
                    best_score = score
                    best_match = {
                        'index': i,
                        'annotation': user_ann,
                        'score': score,
                        'match_details': match_details,
                    }
            
            threshold = std_ann.get('threshold', self.qc_image.tolerance_threshold)
            threshold = 1 - threshold
            
            if best_match and best_match['score'] >= threshold:
                matches.append({
                    'standard': std_ann,
                    'user': best_match['annotation'],
                    'score': best_match['score'],
                    'match_details': best_match['match_details'],
                    'matched': True,
                })
                unmatched_user.pop(best_match['index'])
            else:
                unmatched_standard.append({
                    'standard': std_ann,
                    'best_score': best_match['score'] if best_match else 0,
                })
        
        total = len(standard)
        matched_count = len(matches)
        
        if total == 0:
            overall_score = 1.0
        else:
            score_sum = sum(m['score'] for m in matches)
            potential_max = total
            overall_score = score_sum / potential_max if potential_max > 0 else 0
        
        return {
            'overall_score': round(overall_score, 4),
            'total_standard': total,
            'matched_count': matched_count,
            'unmatched_standard': unmatched_standard,
            'unmatched_user': unmatched_user,
            'matches': matches,
            'passed': overall_score >= self.qc_image.tolerance_threshold,
            'threshold': self.qc_image.tolerance_threshold,
        }

    @transaction.atomic
    def evaluate(self, user_annotations, evaluator=None):
        result = self.match_annotations(user_annotations)
        
        self.qc_assignment.is_evaluated = True
        self.qc_assignment.passed = result['passed']
        self.qc_assignment.match_score = result['overall_score']
        self.qc_assignment.user_annotation = user_annotations
        self.qc_assignment.evaluation_details = result
        self.qc_assignment.evaluated_at = timezone.now()
        self.qc_assignment.save()
        
        QCEvaluationHistory.objects.create(
            qc_assignment=self.qc_assignment,
            evaluator=evaluator,
            match_score=result['overall_score'],
            passed=result['passed'],
            annotation_comparison=result,
        )
        
        self._update_statistics()
        
        return result

    def _update_statistics(self):
        user = self.qc_assignment.assignee
        project = self.qc_assignment.project
        
        stats, created = QCStatistics.objects.get_or_create(
            user=user,
            project=project,
        )
        
        stats.total_qc_tasks += 1
        if self.qc_assignment.passed:
            stats.passed_qc_tasks += 1
        else:
            stats.failed_qc_tasks += 1
        
        all_scores = [
            a.match_score for a in QCAssignment.objects.filter(
                assignee=user,
                project=project,
                is_evaluated=True,
                match_score__isnull=False
            )
        ]
        
        if all_scores:
            stats.average_score = sum(all_scores) / len(all_scores)
            stats.best_score = max(all_scores)
            stats.worst_score = min(all_scores)
        
        stats.last_qc_at = timezone.now()
        stats.save()
        
        overall_stats, created = QCStatistics.objects.get_or_create(
            user=user,
            project=None,
        )
        
        overall_all_scores = [
            a.match_score for a in QCAssignment.objects.filter(
                assignee=user,
                is_evaluated=True,
                match_score__isnull=False
            )
        ]
        
        if overall_all_scores:
            overall_stats.average_score = sum(overall_all_scores) / len(overall_all_scores)
            overall_stats.best_score = max(overall_all_scores)
            overall_stats.worst_score = min(overall_all_scores)
        
        overall_stats.total_qc_tasks = QCAssignment.objects.filter(
            assignee=user,
            is_evaluated=True
        ).count()
        overall_stats.passed_qc_tasks = QCAssignment.objects.filter(
            assignee=user,
            is_evaluated=True,
            passed=True
        ).count()
        overall_stats.failed_qc_tasks = QCAssignment.objects.filter(
            assignee=user,
            is_evaluated=True,
            passed=False
        ).count()
        overall_stats.last_qc_at = timezone.now()
        overall_stats.save()


class QCReportService:
    def __init__(self, project):
        self.project = project

    def get_project_qc_summary(self):
        assignments = QCAssignment.objects.filter(
            project=self.project,
            is_evaluated=True
        )
        
        total = assignments.count()
        if total == 0:
            return {
                'total': 0,
                'passed': 0,
                'failed': 0,
                'pass_rate': 0,
                'average_score': 0,
            }
        
        passed = assignments.filter(passed=True).count()
        failed = assignments.filter(passed=False).count()
        
        from django.db.models import Avg
        avg_score = assignments.aggregate(avg=Avg('match_score'))['avg'] or 0
        
        return {
            'total': total,
            'passed': passed,
            'failed': failed,
            'pass_rate': round(passed / total * 100, 2) if total > 0 else 0,
            'average_score': round(avg_score, 4),
        }

    def get_user_qc_rankings(self):
        from django.db.models import Count, Avg
        
        rankings = QCStatistics.objects.filter(
            project=self.project,
            total_qc_tasks__gt=0
        ).annotate(
            pass_rate=Count('passed_qc_tasks') * 100.0 / Count('total_qc_tasks')
        ).order_by('-average_score', '-pass_rate')
        
        result = []
        for i, stats in enumerate(rankings):
            result.append({
                'rank': i + 1,
                'user_id': stats.user.id,
                'user_name': stats.user.get_full_name(),
                'total_tasks': stats.total_qc_tasks,
                'passed': stats.passed_qc_tasks,
                'failed': stats.failed_qc_tasks,
                'average_score': round(stats.average_score, 4),
                'pass_rate': round(stats.passed_qc_tasks / stats.total_qc_tasks * 100, 2) if stats.total_qc_tasks > 0 else 0,
            })
        
        return result

    def get_low_performing_users(self, threshold=0.7):
        stats = QCStatistics.objects.filter(
            project=self.project,
            total_qc_tasks__gt=0,
            average_score__lt=threshold
        ).select_related('user')
        
        result = []
        for s in stats:
            result.append({
                'user_id': s.user.id,
                'user_name': s.user.get_full_name(),
                'email': s.user.email,
                'total_tasks': s.total_qc_tasks,
                'average_score': round(s.average_score, 4),
                'pass_rate': round(s.passed_qc_tasks / s.total_qc_tasks * 100, 2) if s.total_qc_tasks > 0 else 0,
            })
        
        return result
