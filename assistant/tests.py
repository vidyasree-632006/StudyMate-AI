import json
from datetime import date, timedelta
from unittest.mock import MagicMock, patch
from urllib.error import URLError

from django.test import Client
from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .agent_tools import generate_study_plan
from .forms import StudyPlanForm
from .models import StudyNote, StudyTask
from .ollama import OllamaServiceError, chat as ollama_chat, list_models


class StudyMateViewsTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='learner', password='StrongPass123!')
        self.other_user = User.objects.create_user(
            username='another', password='StrongPass123!'
        )
        self.client.force_login(self.user)

    def test_dashboard_shows_user_scoped_metrics_and_deadlines(self):
        StudyTask.objects.create(
            owner=self.user,
            title='Review algorithms',
            subject='Computer Science',
            due_date=date.today() + timedelta(days=2),
        )
        StudyTask.objects.create(
            owner=self.user,
            title='Completed practice',
            subject='Computer Science',
            due_date=date.today() + timedelta(days=3),
            completed=True,
        )
        StudyTask.objects.create(
            owner=self.user,
            title='Overdue review',
            subject='Computer Science',
            due_date=date.today() - timedelta(days=1),
        )
        StudyTask.objects.create(
            owner=self.other_user,
            title='Private task',
            subject='Physics',
        )
        StudyNote.objects.create(
            owner=self.user,
            title='Big O',
            subject='Computer Science',
            content='Complexity notes',
        )

        response = self.client.get(reverse('dashboard'))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['total_tasks'], 3)
        self.assertEqual(response.context['completed_tasks'], 1)
        self.assertEqual(response.context['pending_tasks'], 2)
        self.assertEqual(response.context['completion_percentage'], 33)
        self.assertEqual(response.context['total_notes'], 1)
        self.assertEqual(
            [task.title for task in response.context['upcoming_deadlines']],
            ['Review algorithms'],
        )
        self.assertEqual(response.context['overdue_count'], 1)
        self.assertEqual(
            [task.title for task in response.context['overdue_tasks']],
            ['Overdue review'],
        )
        self.assertContains(response, 'Review algorithms')
        self.assertNotContains(response, 'Private task')
        for route_name in (
            'task_list',
            'task_create',
            'note_list',
            'chat',
            'study_planner',
            'search',
        ):
            self.assertContains(
                response,
                f'href="{reverse(route_name)}"',
            )

    def test_task_crud_toggle_search_and_owner_isolation(self):
        response = self.client.post(
            reverse('task_create'),
            {
                'title': 'Read about recursion',
                'subject': 'Computer Science',
                'description': 'Review the call stack',
                'due_date': '',
                'priority': 'High',
            },
        )
        task = StudyTask.objects.get(owner=self.user)
        self.assertRedirects(response, reverse('task_list'))
        self.assertEqual(task.title, 'Read about recursion')

        response = self.client.post(
            reverse('task_toggle', args=[task.pk]),
            {'next': 'https://example.invalid'},
        )
        task.refresh_from_db()
        self.assertTrue(task.completed)
        self.assertRedirects(response, reverse('task_list'))
        response = self.client.get(
            reverse('task_list'), {'status': 'completed'}
        )
        self.assertContains(response, 'Read about recursion')

        response = self.client.post(
            reverse('task_edit', args=[task.pk]),
            {
                'title': 'Read about recursion and algorithms',
                'subject': 'Computer Science',
                'description': 'Compare traversal strategies',
                'due_date': '',
                'priority': 'High',
            },
        )
        self.assertRedirects(response, reverse('task_list'))
        task.refresh_from_db()
        self.assertEqual(task.title, 'Read about recursion and algorithms')
        self.assertTrue(task.completed)

        response = self.client.post(reverse('task_toggle', args=[task.pk]))
        task.refresh_from_db()
        self.assertFalse(task.completed)
        self.assertRedirects(response, reverse('task_list'))
        response = self.client.get(reverse('task_list'), {'status': 'pending'})
        self.assertContains(response, task.title)

        response = self.client.get(reverse('task_list'), {'q': 'recursion'})
        self.assertContains(response, 'Read about recursion and algorithms')
        task.refresh_from_db()
        self.assertFalse(task.completed)

        other_task = StudyTask.objects.create(
            owner=self.other_user, title='Hidden', subject='Math'
        )
        self.assertEqual(
            self.client.get(reverse('task_edit', args=[other_task.pk])).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(reverse('task_toggle', args=[other_task.pk])).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(reverse('task_delete', args=[other_task.pk])).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(reverse('task_delete', args=[other_task.pk])).status_code,
            404,
        )
        self.assertTrue(StudyTask.objects.filter(pk=other_task.pk).exists())
        response = self.client.get(reverse('task_delete', args=[task.pk]))
        self.assertContains(response, 'You are about to delete')
        self.assertContains(response, 'Yes, delete it')
        self.assertTrue(StudyTask.objects.filter(pk=task.pk).exists())
        response = self.client.post(reverse('task_delete', args=[task.pk]))
        self.assertRedirects(response, reverse('task_list'))
        self.assertFalse(StudyTask.objects.filter(pk=task.pk).exists())

    def test_task_filters_and_overdue_indicator(self):
        overdue = StudyTask.objects.create(
            owner=self.user,
            title='Past due review',
            subject='Physics',
            due_date=date.today() - timedelta(days=1),
            priority='High',
        )
        unrelated = StudyTask.objects.create(
            owner=self.user,
            title='Upcoming math review',
            subject='Math',
            due_date=date.today() + timedelta(days=2),
            priority='Low',
        )
        response = self.client.get(
            reverse('task_list'),
            {'subject': 'Physics', 'priority': 'High', 'status': 'pending'},
        )
        self.assertContains(response, 'Overdue')
        self.assertContains(response, overdue.title)
        self.assertNotContains(response, unrelated.title)

    def test_note_crud_search_and_owner_isolation(self):
        response = self.client.post(
            reverse('note_create'),
            {
                'title': 'Cell biology',
                'subject': 'Biology',
                'content': 'Mitochondria produce cellular energy.',
            },
        )
        note = StudyNote.objects.get(owner=self.user)
        self.assertRedirects(response, reverse('note_list'))

        response = self.client.get(reverse('note_list'), {'q': 'mitochondria'})
        self.assertContains(response, note.title)
        note_create_url = reverse('note_create')
        self.assertContains(response, f'href="{note_create_url}"')

        physics_note = StudyNote.objects.create(
            owner=self.user,
            title='Forces and motion',
            subject='Physics',
            content='Newtonian mechanics',
        )
        response = self.client.get(reverse('note_list'), {'q': 'Cell biology'})
        self.assertContains(response, note.title)
        self.assertNotContains(response, physics_note.title)
        response = self.client.get(reverse('note_list'), {'q': 'Biology'})
        self.assertContains(response, note.title)
        self.assertNotContains(response, physics_note.title)
        response = self.client.get(reverse('note_list'), {'subject': 'Biology'})
        self.assertContains(response, '<h2>Biology</h2>')
        self.assertContains(response, note.title)
        self.assertNotContains(response, physics_note.title)

        foreign_note = StudyNote.objects.create(
            owner=self.other_user,
            title='Private biology',
            subject='Biology',
            content='Not shared',
        )
        self.assertEqual(
            self.client.get(reverse('note_edit', args=[foreign_note.pk])).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(reverse('note_delete', args=[foreign_note.pk])).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(reverse('note_delete', args=[foreign_note.pk])).status_code,
            404,
        )
        self.assertTrue(StudyNote.objects.filter(pk=foreign_note.pk).exists())
        self.client.post(
            reverse('note_edit', args=[note.pk]),
            {'title': 'Cell biology revised', 'subject': 'Biology', 'content': 'Updated'},
        )
        note.refresh_from_db()
        self.assertEqual(note.title, 'Cell biology revised')
        response = self.client.get(reverse('note_delete', args=[note.pk]))
        self.assertContains(response, 'You are about to delete')
        self.assertContains(response, 'Yes, delete it')
        self.assertTrue(StudyNote.objects.filter(pk=note.pk).exists())
        response = self.client.post(reverse('note_delete', args=[note.pk]))
        self.assertRedirects(response, reverse('note_list'))
        self.assertFalse(StudyNote.objects.filter(pk=note.pk).exists())

    def test_task_and_note_forms_reject_invalid_submissions(self):
        response = self.client.post(
            reverse('task_create'),
            {
                'title': '',
                'subject': '',
                'description': 'Missing required fields',
                'due_date': 'not-a-date',
                'priority': 'Urgent',
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn('title', response.context['form'].errors)
        self.assertIn('subject', response.context['form'].errors)
        self.assertIn('due_date', response.context['form'].errors)
        self.assertIn('priority', response.context['form'].errors)
        self.assertFalse(StudyTask.objects.filter(owner=self.user).exists())

        response = self.client.post(
            reverse('note_create'),
            {'title': '', 'subject': '', 'content': ''},
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn('title', response.context['form'].errors)
        self.assertIn('subject', response.context['form'].errors)
        self.assertIn('content', response.context['form'].errors)
        self.assertFalse(StudyNote.objects.filter(owner=self.user).exists())

    def test_global_search_only_returns_current_users_records(self):
        StudyTask.objects.create(owner=self.user, title='Searchable topic', subject='Math')
        StudyTask.objects.create(owner=self.other_user, title='Searchable private', subject='Math')
        response = self.client.get(reverse('search'), {'q': 'Searchable'})
        self.assertContains(response, 'Searchable topic')
        self.assertNotContains(response, 'Searchable private')

    @patch('assistant.views.list_models', return_value=['qwen2.5:latest'])
    @patch('assistant.agent_tools.ollama_chat', return_value='Start with the base case.')
    def test_chat_uses_saved_notes_and_keeps_history(self, mock_chat, _mock_models):
        StudyNote.objects.create(
            owner=self.user,
            title='Recursion',
            subject='Programming',
            content='A recursive function calls itself and needs a base case.',
        )
        StudyNote.objects.create(
            owner=self.other_user,
            title='Private recursion',
            subject='Programming',
            content='Private saved note material.',
        )
        response = self.client.post(
            reverse('chat'),
            {'question': 'Explain recursion simply', 'model': 'qwen2.5:latest'},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Start with the base case.')
        prompt = mock_chat.call_args.args[1][0]['content']
        self.assertIn('base case', prompt)
        self.assertNotIn('Private saved note material.', prompt)
        self.assertEqual(len(self.client.session[f'studymate_chat_{self.user.pk}']), 2)
        _mock_models.assert_called_once_with()

    @override_settings(OLLAMA_MODEL='llama3.2:3b')
    @patch('assistant.views.list_models', return_value=['llama3.2:3b'])
    @patch('assistant.agent_tools.ollama_chat', return_value='Start with the base case.')
    def test_chat_defaults_to_llama_and_displays_ollama_response(
        self, mock_chat, _mock_models
    ):
        response = self.client.get(reverse('chat'))
        self.assertEqual(response.context['form']['model'].value(), 'llama3.2:3b')

        response = self.client.post(
            reverse('chat'),
            {'question': 'Explain recursion simply', 'model': 'llama3.2:3b'},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Start with the base case.')
        self.assertEqual(mock_chat.call_args.args[0], 'llama3.2:3b')
        self.assertEqual(_mock_models.call_count, 2)

    @patch(
        'assistant.views.list_models',
        side_effect=OllamaServiceError('Ollama is unavailable.'),
    )
    def test_chat_task_tool_works_without_ollama(self, _mock_models):
        StudyTask.objects.create(
            owner=self.user,
            title='Review calculus',
            subject='Math',
            due_date=timezone.localdate() + timedelta(days=2),
        )
        StudyTask.objects.create(
            owner=self.other_user,
            title='Private calculus task',
            subject='Math',
            due_date=timezone.localdate() + timedelta(days=1),
        )
        response = self.client.post(
            reverse('chat'),
            {'question': 'What assignments are pending?', 'model': ''},
        )
        self.assertContains(response, 'Review calculus')
        self.assertNotContains(response, 'Private calculus task')
        self.assertContains(response, 'Ollama is unavailable.')
        response = self.client.post(
            reverse('chat'),
            {'question': 'When is my next deadline?', 'model': ''},
        )
        self.assertContains(response, 'Review calculus')
        self.assertNotContains(response, 'Private calculus task')
        response = self.client.post(
            reverse('chat'),
            {'question': 'Show me all my tasks', 'model': ''},
        )
        self.assertContains(response, 'Review calculus')
        self.assertNotContains(response, 'Private calculus task')
        self.assertTrue(
            StudyTask.objects.filter(
                owner=self.user, title='Review calculus', completed=False
            ).exists()
        )
        self.assertEqual(_mock_models.call_count, 3)

    @patch('assistant.views.list_models', return_value=['qwen2.5:latest'])
    @patch('assistant.agent_tools.ollama_chat', return_value='A concise notes summary.')
    def test_chat_summarizes_recent_notes_without_a_topic(
        self, mock_chat, _mock_models
    ):
        StudyNote.objects.create(
            owner=self.user,
            title='Cell biology',
            subject='Biology',
            content='Cells use mitochondria to produce usable energy.',
        )
        StudyNote.objects.create(
            owner=self.other_user,
            title='Private biology',
            subject='Biology',
            content='This note belongs to another user.',
        )
        response = self.client.post(
            reverse('chat'),
            {'question': 'Summarize my notes', 'model': 'qwen2.5:latest'},
        )

        self.assertContains(response, 'A concise notes summary.')
        prompt = mock_chat.call_args.args[1][1]['content']
        self.assertIn('Cells use mitochondria', prompt)
        self.assertNotIn('This note belongs to another user.', prompt)
        _mock_models.assert_called_once_with()

    @override_settings(OLLAMA_MODEL='llama3.2:3b')
    @patch('assistant.views.list_models', return_value=['llama3.2:3b'])
    @patch('assistant.agent_tools.ollama_chat')
    def test_study_plan_validation_and_generation(self, mock_chat, _mock_models):
        response = self.client.get(reverse('study_planner'))
        self.assertEqual(response.context['form']['model'].value(), 'llama3.2:3b')
        self.assertEqual(
            response.context['form']['start_date'].value(),
            timezone.localdate(),
        )

        start_date = timezone.localdate()
        exam_date = start_date + timedelta(days=7)
        mock_chat.return_value = json.dumps(
            {
                'days': [
                    {
                        'date': (start_date + timedelta(days=offset)).isoformat(),
                        'sessions': [
                            {
                                'activity': 'Algebra practice',
                                'minutes': 30,
                                'break_after_minutes': 5,
                            }
                        ],
                        'goal': 'Complete algebra practice problems.',
                    }
                    for offset in range(8)
                ]
            }
        )
        response = self.client.post(
            reverse('study_planner'),
            {
                'subjects': 'Math, Physics',
                'topics': 'Algebra, motion',
                'available_hours': '4',
                'start_date': start_date.isoformat(),
                'exam_date': exam_date.isoformat(),
                'difficulty': 'moderate',
                'model': 'llama3.2:3b',
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Algebra practice')
        mock_chat.assert_called_once()
        self.assertEqual(mock_chat.call_args.args[0], 'llama3.2:3b')
        planner_prompt = mock_chat.call_args.args[1][1]['content']
        self.assertIn(start_date.isoformat(), planner_prompt)
        self.assertIn(exam_date.isoformat(), planner_prompt)
        self.assertEqual(mock_chat.call_args.kwargs['format'], 'json')

        response = self.client.post(
            reverse('study_planner'),
            {
                'subjects': 'Math',
                'topics': 'Algebra',
                'available_hours': '4',
                'start_date': start_date.isoformat(),
                'exam_date': (start_date - timedelta(days=1)).isoformat(),
                'difficulty': 'moderate',
                'model': 'llama3.2:3b',
            },
        )
        self.assertContains(response, 'Exam date must be today or later.')
        self.assertEqual(mock_chat.call_count, 1)
        self.assertEqual(_mock_models.call_count, 3)

    @patch('assistant.views.list_models', return_value=['llama3.2:3b'])
    @patch('assistant.views.generate_study_plan')
    def test_study_planner_rejects_exam_before_start(
        self, mock_generate, _mock_models
    ):
        start_date = timezone.localdate() + timedelta(days=2)
        response = self.client.post(
            reverse('study_planner'),
            {
                'subjects': 'Math',
                'topics': 'Algebra',
                'available_hours': '2',
                'start_date': start_date.isoformat(),
                'exam_date': (start_date - timedelta(days=1)).isoformat(),
                'difficulty': 'moderate',
                'model': 'llama3.2:3b',
            },
        )

        self.assertContains(
            response, 'Exam date must be on or after the study start date.'
        )
        mock_generate.assert_not_called()
        _mock_models.assert_called_once_with()

    @patch('assistant.views.list_models', return_value=['llama3.2:3b'])
    @patch(
        'assistant.views.generate_study_plan',
        side_effect=OllamaServiceError(
            'Ollama could not generate a valid study plan between the selected dates.'
        ),
    )
    def test_study_planner_displays_invalid_schedule_error(
        self, _mock_generate, _mock_models
    ):
        today = timezone.localdate()
        response = self.client.post(
            reverse('study_planner'),
            {
                'subjects': 'Math',
                'topics': 'Algebra',
                'available_hours': '1',
                'start_date': today.isoformat(),
                'exam_date': today.isoformat(),
                'difficulty': 'easy',
                'model': 'llama3.2:3b',
            },
        )

        self.assertContains(
            response,
            'Ollama could not generate a valid study plan between the selected dates.',
        )
        _mock_generate.assert_called_once()
        _mock_models.assert_called_once_with()

    def test_registration_login_and_logout(self):
        self.client.logout()
        response = self.client.post(
            reverse('register'),
            {
                'username': 'newlearner',
                'email': 'new@example.com',
                'password1': 'StudySafe123!Password',
                'password2': 'StudySafe123!Password',
            },
        )
        self.assertRedirects(response, reverse('dashboard'))
        self.assertTrue(User.objects.filter(username='newlearner').exists())
        response = self.client.post(reverse('logout'))
        self.assertRedirects(response, reverse('login'))
        self.assertRedirects(self.client.get(reverse('dashboard')), reverse('login') + '?next=/')

    def test_private_pages_require_authentication(self):
        task = StudyTask.objects.create(
            owner=self.user, title='Private task', subject='Math'
        )
        note = StudyNote.objects.create(
            owner=self.user,
            title='Private note',
            subject='Math',
            content='Private study material',
        )
        private_urls = (
            reverse('dashboard'),
            reverse('task_list'),
            reverse('task_create'),
            reverse('task_edit', args=[task.pk]),
            reverse('task_delete', args=[task.pk]),
            reverse('note_list'),
            reverse('note_create'),
            reverse('note_edit', args=[note.pk]),
            reverse('note_delete', args=[note.pk]),
            reverse('search'),
            reverse('chat'),
            reverse('study_planner'),
        )
        self.client.logout()

        for url in private_urls:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 302)
                self.assertTrue(response.url.startswith(reverse('login')))

    def test_post_views_require_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        response = client.post(
            reverse('task_create'),
            {'title': 'No token', 'subject': 'Math', 'priority': 'Low'},
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(StudyTask.objects.filter(title='No token').exists())


class OllamaClientTests(TestCase):
    @patch('assistant.ollama.urlopen')
    def test_lists_installed_models_and_reads_chat_response(self, mock_urlopen):
        response = MagicMock()
        response.__enter__.return_value = response
        response.read.side_effect = [
            json.dumps({'models': [{'name': 'qwen2.5:3b'}]}).encode(),
            json.dumps({'message': {'content': 'A base case stops recursion.'}}).encode(),
        ]
        mock_urlopen.return_value = response

        self.assertEqual(list_models(), ['qwen2.5:3b'])
        self.assertEqual(
            ollama_chat(
                'qwen2.5:3b',
                [{'role': 'user', 'content': 'Return a JSON object'}],
                format='json',
            ),
            'A base case stops recursion.',
        )
        payload = json.loads(mock_urlopen.call_args.args[0].data.decode())
        self.assertEqual(payload['model'], 'qwen2.5:3b')
        self.assertFalse(payload['stream'])
        self.assertEqual(payload['format'], 'json')

    @patch('assistant.ollama.urlopen', side_effect=URLError('connection refused'))
    def test_reports_local_service_unavailable(self, _mock_urlopen):
        with self.assertRaisesRegex(OllamaServiceError, 'Could not connect to Ollama'):
            list_models()
        _mock_urlopen.assert_called_once()

    @patch('assistant.ollama.urlopen', side_effect=TimeoutError)
    def test_reports_ollama_request_timeout(self, _mock_urlopen):
        with self.assertRaisesRegex(OllamaServiceError, 'did not respond within 180 seconds'):
            list_models()
        _mock_urlopen.assert_called_once()


class StudyPlanDateValidationTests(SimpleTestCase):
    @staticmethod
    def _schedule(dates):
        return json.dumps(
            {
                'days': [
                    {
                        'date': study_date.isoformat(),
                        'sessions': [
                            {
                                'activity': 'Review the assigned topic',
                                'minutes': 30,
                                'break_after_minutes': 5,
                            }
                        ],
                        'goal': 'Complete the daily practice.',
                    }
                    for study_date in dates
                ]
            }
        )

    @staticmethod
    def _generate(start_date, exam_date):
        return generate_study_plan(
            'llama3.2:3b',
            subjects='Math',
            topics='Algebra',
            available_hours=1,
            start_date=start_date,
            exam_date=exam_date,
            difficulty='moderate',
        )

    @patch('assistant.agent_tools.ollama_chat')
    def test_accepts_all_dates_within_requested_range(self, mock_chat):
        start_date = timezone.localdate()
        exam_date = start_date + timedelta(days=2)
        mock_chat.return_value = self._schedule(
            [start_date + timedelta(days=offset) for offset in range(3)]
        )

        plan = self._generate(start_date, exam_date)

        self.assertIn(start_date.strftime('%A, %B %d, %Y'), plan)
        self.assertIn(exam_date.strftime('%A, %B %d, %Y'), plan)
        self.assertEqual(plan.count('Review the assigned topic'), 3)
        mock_chat.assert_called_once()

    @patch('assistant.agent_tools.ollama_chat')
    def test_regenerates_a_date_before_the_start_date(self, mock_chat):
        start_date = timezone.localdate()
        exam_date = start_date + timedelta(days=1)
        mock_chat.side_effect = [
            self._schedule([start_date - timedelta(days=1), exam_date]),
            self._schedule([start_date, exam_date]),
        ]

        plan = self._generate(start_date, exam_date)

        self.assertNotIn(
            (start_date - timedelta(days=1)).strftime('%A, %B %d, %Y'),
            plan,
        )
        self.assertEqual(mock_chat.call_count, 2)

    @patch('assistant.agent_tools.ollama_chat')
    def test_rejects_dates_after_exam_after_retry(self, mock_chat):
        start_date = timezone.localdate()
        exam_date = start_date + timedelta(days=1)
        invalid_schedule = self._schedule(
            [exam_date + timedelta(days=1), exam_date + timedelta(days=3)]
        )
        mock_chat.return_value = invalid_schedule

        with self.assertRaisesRegex(
            OllamaServiceError, 'could not generate a valid study plan'
        ):
            self._generate(start_date, exam_date)

        self.assertEqual(mock_chat.call_count, 2)

    @patch('assistant.agent_tools.ollama_chat')
    def test_corrects_a_consecutive_date_shift_after_retry(self, mock_chat):
        start_date = timezone.localdate()
        exam_date = start_date + timedelta(days=1)
        shifted_dates = [
            start_date - timedelta(days=3),
            start_date - timedelta(days=2),
        ]
        mock_chat.return_value = self._schedule(shifted_dates)

        plan = self._generate(start_date, exam_date)

        self.assertIn(start_date.strftime('%A, %B %d, %Y'), plan)
        self.assertIn(exam_date.strftime('%A, %B %d, %Y'), plan)
        self.assertNotIn(
            shifted_dates[0].strftime('%A, %B %d, %Y'), plan
        )
        self.assertEqual(plan.count('Review the assigned topic'), 2)
        self.assertEqual(mock_chat.call_count, 2)

    @patch('assistant.agent_tools.ollama_chat')
    def test_exam_today_rejects_future_dates_and_retries(self, mock_chat):
        today = timezone.localdate()
        mock_chat.side_effect = [
            self._schedule([today + timedelta(days=1)]),
            self._schedule([today]),
        ]

        plan = self._generate(today, today)

        self.assertIn(today.strftime('%A, %B %d, %Y'), plan)
        self.assertNotIn(
            (today + timedelta(days=1)).strftime('%A, %B %d, %Y'), plan
        )
        self.assertEqual(mock_chat.call_count, 2)

    def test_rejects_exam_date_before_start_without_calling_ollama(self):
        start_date = timezone.localdate() + timedelta(days=1)
        exam_date = start_date - timedelta(days=1)
        with patch('assistant.agent_tools.ollama_chat') as mock_chat:
            with self.assertRaisesRegex(
                OllamaServiceError, 'on or after the study start date'
            ):
                self._generate(start_date, exam_date)
        mock_chat.assert_not_called()

    def test_form_rejects_invalid_exam_dates(self):
        today = timezone.localdate()
        base_data = {
            'subjects': 'Math',
            'topics': 'Algebra',
            'available_hours': '1',
            'start_date': today.isoformat(),
            'difficulty': 'moderate',
            'model': 'llama3.2:3b',
        }
        past_exam_form = StudyPlanForm(
            {**base_data, 'exam_date': (today - timedelta(days=1)).isoformat()},
            models=['llama3.2:3b'],
        )
        malformed_exam_form = StudyPlanForm(
            {**base_data, 'exam_date': 'not-a-date'},
            models=['llama3.2:3b'],
        )

        self.assertFalse(past_exam_form.is_valid())
        self.assertIn('Exam date must be today or later.', past_exam_form.errors['exam_date'])
        self.assertFalse(malformed_exam_form.is_valid())
        self.assertIn('exam_date', malformed_exam_form.errors)
