from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User


class RegistrationForm(UserCreationForm):
    display_name = forms.CharField(max_length=100, label="Your name")
    profile_image = forms.ImageField(label="Profile image")
    class_names = forms.CharField(
        label="Classes you teach",
        help_text="Enter one or more class names, separated by commas or new lines.",
        widget=forms.Textarea(attrs={"rows": 3}),
    )
    email = forms.EmailField(required=True)

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "email", "display_name", "profile_image", "password1", "password2")


class ClassNamesForm(forms.Form):
    class_names = forms.CharField(
        label="Classes you teach",
        help_text="Enter one or more class names, separated by commas or new lines.",
        widget=forms.Textarea(attrs={"rows": 4}),
    )
