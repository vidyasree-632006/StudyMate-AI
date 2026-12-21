from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.contrib.auth.models import User
from django.utils import timezone

from .models import StudyNote, StudyTask


class StyledModelForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.setdefault('class', 'form-control')


class StudyTaskForm(StyledModelForm):
    class Meta:
        model = StudyTask
        fields = ('title', 'subject', 'description', 'due_date', 'priority')
        widgets = {
            'description': forms.Textarea(attrs={'rows': 4}),
            'due_date': forms.DateInput(attrs={'type': 'date'}),
        }


class StudyNoteForm(StyledModelForm):
    class Meta:
        model = StudyNote
        fields = ('title', 'subject', 'content')
        widgets = {'content': forms.Textarea(attrs={'rows': 12})}


class RegistrationForm(UserCreationForm):
    email = forms.EmailField(required=True)

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ('username', 'email')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs['class'] = 'form-control'


class StyledAuthenticationForm(AuthenticationForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs['class'] = 'form-control'


class StudyPlanForm(forms.Form):
    subjects = forms.CharField(
        max_length=500,
        help_text='Separate subjects with commas.',
    )
    topics = forms.CharField(
        widget=forms.Textarea(attrs={'rows': 4}),
        max_length=3000,
        help_text='List the topics you need to cover.',
    )
    start_date = forms.DateField(
        initial=timezone.localdate,
        widget=forms.DateInput(attrs={'type': 'date'}),
    )
    available_hours = forms.DecimalField(
        min_value=0.5,
        max_value=16,
        max_digits=4,
        decimal_places=1,
        label='Available study hours per day',
    )
    exam_date = forms.DateField(widget=forms.DateInput(attrs={'type': 'date'}))
    difficulty = forms.ChoiceField(
        choices=(
            ('easy', 'Easy'),
            ('moderate', 'Moderate'),
            ('challenging', 'Challenging'),
        )
    )

    def __init__(self, *args, models=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['model'] = forms.ChoiceField(
            choices=[(model, model) for model in models],
            required=True,
            label='Ollama model',
        )
        for field in self.fields.values():
            field.widget.attrs['class'] = 'form-control'

    def clean_exam_date(self):
        exam_date = self.cleaned_data['exam_date']
        if exam_date < timezone.localdate():
            raise forms.ValidationError('Exam date must be today or later.')
        return exam_date

    def clean(self):
        cleaned_data = super().clean()
        start_date = cleaned_data.get('start_date')
        exam_date = cleaned_data.get('exam_date')
        if start_date and exam_date and exam_date < start_date:
            self.add_error(
                'exam_date',
                'Exam date must be on or after the study start date.',
            )
        return cleaned_data


class ChatForm(forms.Form):
    question = forms.CharField(
        max_length=2000,
        widget=forms.Textarea(attrs={'rows': 3, 'placeholder': 'Ask a question...'}),
    )
    model = forms.ChoiceField(required=False)

    def __init__(self, *args, models=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['model'].choices = [('', 'Select an installed model')] + [
            (model, model) for model in models
        ]
        self.fields['model'].widget.attrs['class'] = 'form-control'
