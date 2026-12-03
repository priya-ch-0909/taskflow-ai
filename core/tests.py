import json
from datetime import timedelta
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from core.ai_engine import analyze_task_input, parse_natural_date
from core.models import Project, Task, User


class OfflineAIEngineTests(TestCase):
    def test_natural_date_parsing(self):
        today = timezone.localdate()
        d, phrase = parse_natural_date('Finish this tomorrow', reference_date=today)
        self.assertEqual(d, today + timedelta(days=1))
        self.assertEqual(phrase, 'tomorrow')

        d_fri, _ = parse_natural_date('next friday', reference_date=today)
        self.assertIsNotNone(d_fri)
        self.assertEqual(d_fri.weekday(), 4)

    def test_analyze_task_input(self):
        res = analyze_task_input(
            'Urgent SQLite database migration',
            'Fix broken foreign key schema immediately',
            'tomorrow',
        )
        self.assertEqual(res['category'], 'Database')
        self.assertEqual(res['priority'], 'urgent')
        self.assertGreaterEqual(res['estimated_hours'], 3.0)
        self.assertNotEqual(res['due_date'], '')


class PermissionsAndKanbanTests(TestCase):
    def setUp(self):
        self.manager = User.objects.create_user('mgr', password='pw', role=User.ROLE_MANAGER)
        self.member = User.objects.create_user('mem', password='pw', role=User.ROLE_MEMBER)
        self.other = User.objects.create_user('oth', password='pw', role=User.ROLE_MEMBER)
        self.project = Project.objects.create(name='Alpha', created_by=self.manager)
        self.project.members.add(self.manager, self.member, self.other)
        self.task = Task.objects.create(
            project=self.project, title='Build API', created_by=self.manager, assigned_to=self.member
        )

    def test_member_cannot_create_project_or_task(self):
        self.client.login(username='mem', password='pw')
        r1 = self.client.get(reverse('project_create'))
        self.assertEqual(r1.status_code, 302)
        r2 = self.client.get(reverse('task_create'))
        self.assertEqual(r2.status_code, 302)

    def test_kanban_ajax_move_permissions(self):
        # Assigned member can move their task
        self.client.login(username='mem', password='pw')
        res = self.client.post(
            reverse('api_move_task'),
            data=json.dumps({'task_id': self.task.pk, 'status': 'in_progress', 'ordered_ids': [self.task.pk]}),
            content_type='application/json',
        )
        self.assertEqual(res.status_code, 200)
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, 'in_progress')

        # Other member cannot move someone else's task
        self.client.login(username='oth', password='pw')
        res2 = self.client.post(
            reverse('api_move_task'),
            data=json.dumps({'task_id': self.task.pk, 'status': 'done', 'ordered_ids': [self.task.pk]}),
            content_type='application/json',
        )
        self.assertEqual(res2.status_code, 403)

    def test_unassigned_task_detail_renders(self):
        unassigned = Task.objects.create(
            project=self.project, title='Unassigned Task', created_by=self.manager
        )
        self.client.login(username='mgr', password='pw')
        res = self.client.get(reverse('task_detail', args=[unassigned.pk]))
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, 'Unassigned')

    def test_analytics_endpoint(self):
        self.client.login(username='mgr', password='pw')
        res = self.client.get(reverse('api_analytics'))
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertIn('trend', data)
        self.assertIn('status', data)
        self.assertIn('priority', data)
        self.assertIn('workload', data)
