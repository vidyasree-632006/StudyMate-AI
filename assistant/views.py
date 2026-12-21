from datetime import timedelta

from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.conf import settings
from django.db.models import Q
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST, require_http_methods

from .agent_tools import (
    generate_study_plan,
    run_study_agent,
    task_query_intent,
)
from .forms import (
    ChatForm,
    RegistrationForm,
    StudyNoteForm,
    StudyPlanForm,
    StudyTaskForm,
)
from .models import StudyNote, StudyTask
from .ollama import OllamaServiceError, list_models


@login_required
def dashboard(request: HttpRequest) -> HttpResponse:
    tasks = StudyTask.objects.filter(owner=request.user)
    total_tasks = tasks.count()
    completed_tasks = tasks.filter(completed=True).count()
    today = timezone.localdate()
    upcoming_deadlines = tasks.filter(
        completed=False,
        due_date__gte=today,
        due_date__lte=today + timedelta(days=14),
    ).order_by('due_date')[:5]
    context = {
        'total_tasks': total_tasks,
        'completed_tasks': completed_tasks,
        'pending_tasks': total_tasks - completed_tasks,
        'total_notes': StudyNote.objects.filter(owner=request.user).count(),
        'completion_percentage': (
            round(completed_tasks / total_tasks * 100) if total_tasks else 0
        ),
        'upcoming_deadlines': upcoming_deadlines,
        'today': today,
        'overdue_tasks': tasks.filter(completed=False, due_date__lt=today)
        .order_by('due_date')[:5],
        'overdue_count': tasks.filter(completed=False, due_date__lt=today).count(),
        'recent_tasks': tasks.order_by('-created_at')[:5],
        'recent_notes': StudyNote.objects.filter(owner=request.user)
        .order_by('-updated_at')[:5],
    }
    return render(request, 'assistant/dashboard.html', context)


@login_required
def task_list(request: HttpRequest) -> HttpResponse:
    tasks = StudyTask.objects.filter(owner=request.user)
    query = request.GET.get('q', '').strip()
    subject = request.GET.get('subject', '').strip()
    priority = request.GET.get('priority', '').strip()
    status = request.GET.get('status', '').strip()
    if query:
        tasks = tasks.filter(
            Q(title__icontains=query)
            | Q(subject__icontains=query)
            | Q(description__icontains=query)
        )
    if subject:
        tasks = tasks.filter(subject__iexact=subject)
    if priority in dict(StudyTask.PRIORITY_CHOICES):
        tasks = tasks.filter(priority=priority)
    if status == 'completed':
        tasks = tasks.filter(completed=True)
    elif status == 'pending':
        tasks = tasks.filter(completed=False)
    context = {
        'tasks': tasks.order_by('completed', 'due_date', '-created_at'),
        'subjects': StudyTask.objects.filter(owner=request.user)
        .order_by('subject')
        .values_list('subject', flat=True)
        .distinct(),
        'query': query,
        'selected_subject': subject,
        'selected_priority': priority,
        'selected_status': status,
        'priorities': StudyTask.PRIORITY_CHOICES,
        'today': timezone.localdate(),
    }
    return render(request, 'assistant/task_list.html', context)


@login_required
@require_http_methods(['GET', 'POST'])
def task_create(request: HttpRequest) -> HttpResponse:
    form = StudyTaskForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        task = form.save(commit=False)
        task.owner = request.user
        task.save()
        messages.success(request, 'Study task created.')
        return redirect('task_list')
    return render(
        request,
        'assistant/task_form.html',
        {'form': form, 'page_title': 'Add a study task'},
    )


@login_required
@require_http_methods(['GET', 'POST'])
def task_edit(request: HttpRequest, pk: int) -> HttpResponse:
    task = get_object_or_404(StudyTask, pk=pk, owner=request.user)
    form = StudyTaskForm(request.POST or None, instance=task)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Study task updated.')
        return redirect('task_list')
    return render(
        request,
        'assistant/task_form.html',
        {'form': form, 'page_title': 'Edit study task'},
    )


@login_required
@require_http_methods(['GET', 'POST'])
def task_delete(request: HttpRequest, pk: int) -> HttpResponse:
    task = get_object_or_404(StudyTask, pk=pk, owner=request.user)
    if request.method == 'POST':
        task.delete()
        messages.success(request, 'Study task deleted.')
        return redirect('task_list')
    return render(
        request,
        'assistant/confirm_delete.html',
        {'object': task, 'cancel_url': 'task_list'},
    )


@login_required
@require_POST
def task_toggle(request: HttpRequest, pk: int) -> HttpResponse:
    task = get_object_or_404(StudyTask, pk=pk, owner=request.user)
    task.completed = not task.completed
    task.save(update_fields=['completed'])
    messages.success(
        request,
        'Task marked complete.' if task.completed else 'Task marked pending.',
    )
    return redirect('task_list')


@login_required
def note_list(request: HttpRequest) -> HttpResponse:
    notes = StudyNote.objects.filter(owner=request.user)
    query = request.GET.get('q', '').strip()
    subject = request.GET.get('subject', '').strip()
    if query:
        notes = notes.filter(
            Q(title__icontains=query)
            | Q(subject__icontains=query)
            | Q(content__icontains=query)
        )
    if subject:
        notes = notes.filter(subject__iexact=subject)
    return render(
        request,
        'assistant/note_list.html',
        {
            'notes': notes.order_by('subject', '-updated_at'),
            'subjects': StudyNote.objects.filter(owner=request.user)
            .order_by('subject')
            .values_list('subject', flat=True)
            .distinct(),
            'query': query,
            'selected_subject': subject,
        },
    )


@login_required
@require_http_methods(['GET', 'POST'])
def note_create(request: HttpRequest) -> HttpResponse:
    form = StudyNoteForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        note = form.save(commit=False)
        note.owner = request.user
        note.save()
        messages.success(request, 'Study note created.')
        return redirect('note_list')
    return render(
        request,
        'assistant/note_form.html',
        {'form': form, 'page_title': 'Create a study note'},
    )


@login_required
@require_http_methods(['GET', 'POST'])
def note_edit(request: HttpRequest, pk: int) -> HttpResponse:
    note = get_object_or_404(StudyNote, pk=pk, owner=request.user)
    form = StudyNoteForm(request.POST or None, instance=note)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Study note updated.')
        return redirect('note_list')
    return render(
        request,
        'assistant/note_form.html',
        {'form': form, 'page_title': 'Edit study note'},
    )


@login_required
@require_http_methods(['GET', 'POST'])
def note_delete(request: HttpRequest, pk: int) -> HttpResponse:
    note = get_object_or_404(StudyNote, pk=pk, owner=request.user)
    if request.method == 'POST':
        note.delete()
        messages.success(request, 'Study note deleted.')
        return redirect('note_list')
    return render(
        request,
        'assistant/confirm_delete.html',
        {'object': note, 'cancel_url': 'note_list'},
    )


@login_required
def search(request: HttpRequest) -> HttpResponse:
    query = request.GET.get('q', '').strip()
    tasks = StudyTask.objects.filter(owner=request.user)
    notes = StudyNote.objects.filter(owner=request.user)
    if query:
        tasks = tasks.filter(
            Q(title__icontains=query)
            | Q(subject__icontains=query)
            | Q(description__icontains=query)
        )
        notes = notes.filter(
            Q(title__icontains=query)
            | Q(subject__icontains=query)
            | Q(content__icontains=query)
        )
    return render(
        request,
        'assistant/search_results.html',
        {
            'query': query,
            'tasks': tasks.order_by('due_date')[:20],
            'notes': notes.order_by('-updated_at')[:20],
        },
    )


def register(request: HttpRequest) -> HttpResponse:
    if request.user.is_authenticated:
        return redirect('dashboard')
    form = RegistrationForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        user = form.save()
        login(request, user)
        messages.success(request, 'Welcome to StudyMate AI.')
        return redirect('dashboard')
    return render(request, 'assistant/register.html', {'form': form})


@require_POST
def logout_view(request: HttpRequest) -> HttpResponse:
    logout(request)
    return redirect('login')


@login_required
def chat_view(request: HttpRequest) -> HttpResponse:
    history_key = f'studymate_chat_{request.user.pk}'
    history = request.session.get(history_key, [])
    model_names = []
    connection_error = ''
    try:
        model_names = list_models()
    except OllamaServiceError as exc:
        connection_error = str(exc)

    answer = ''
    preferred_model = (
        settings.OLLAMA_MODEL
        if settings.OLLAMA_MODEL in model_names
        else (model_names[0] if model_names else '')
    )
    form = ChatForm(
        request.POST or None,
        models=model_names,
        initial={'model': preferred_model},
    )
    if request.method == 'POST' and request.POST.get('action') == 'clear':
        request.session.pop(history_key, None)
        return redirect('chat')
    if request.method == 'POST' and form.is_valid():
        question = form.cleaned_data['question'].strip()
        selected_model = form.cleaned_data['model']
        if not question:
            form.add_error('question', 'Enter a question.')
        else:
            is_local_tool = task_query_intent(question) is not None
            if not is_local_tool and selected_model not in model_names:
                messages.error(
                    request,
                    'Select an installed Ollama model. Check the model list below.',
                )
            else:
                try:
                    answer = run_study_agent(
                        request.user, question, selected_model, history
                    )
                except OllamaServiceError as exc:
                    messages.error(request, str(exc))
            if answer:
                history = [*history[-20:], {'role': 'user', 'content': question},
                           {'role': 'assistant', 'content': answer}]
                request.session[history_key] = history
                request.session.modified = True
    return render(
        request,
        'assistant/chat.html',
        {
            'form': form,
            'history': history,
            'models': model_names,
            'connection_error': connection_error,
        },
    )


@login_required
@require_http_methods(['GET', 'POST'])
def study_planner(request: HttpRequest) -> HttpResponse:
    model_names = []
    connection_error = ''
    try:
        model_names = list_models()
    except OllamaServiceError as exc:
        connection_error = str(exc)
    form = StudyPlanForm(
        request.POST or None,
        models=model_names,
        initial={
            'model': (
                settings.OLLAMA_MODEL
                if settings.OLLAMA_MODEL in model_names
                else (model_names[0] if model_names else '')
            )
        },
    )
    plan = ''
    if request.method == 'POST' and form.is_valid():
        selected_model = form.cleaned_data['model']
        if selected_model not in model_names:
            messages.error(request, 'Choose an installed Ollama model.')
        else:
            data = form.cleaned_data
            try:
                plan = generate_study_plan(
                    selected_model,
                    subjects=data['subjects'],
                    topics=data['topics'],
                    available_hours=data['available_hours'],
                    start_date=data['start_date'],
                    exam_date=data['exam_date'],
                    difficulty=data['difficulty'],
                )
            except OllamaServiceError as exc:
                messages.error(request, str(exc))
    return render(
        request,
        'assistant/planner.html',
        {
            'form': form,
            'plan': plan,
            'models': model_names,
            'connection_error': connection_error,
        },
    )
