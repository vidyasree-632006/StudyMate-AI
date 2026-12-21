from django.contrib import admin
from .models import StudyTask, StudyNote


@admin.register(StudyTask)
class StudyTaskAdmin(admin.ModelAdmin):
    list_display = ('title', 'subject', 'owner', 'priority', 'due_date', 'completed')
    list_filter = ('priority', 'completed', 'subject')
    search_fields = ('title', 'subject')


@admin.register(StudyNote)
class StudyNoteAdmin(admin.ModelAdmin):
    list_display = ('title', 'subject', 'owner', 'created_at', 'updated_at')
    search_fields = ('title', 'subject')