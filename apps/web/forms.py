"""Forms for the web app."""

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError

from apps.common.messages import EMAIL_ALREADY_EXISTS, INVALID_CREDENTIALS

User = get_user_model()


class LoginForm(forms.Form):
    email = forms.EmailField(label="ایمیل")
    password = forms.CharField(label="رمز عبور", widget=forms.PasswordInput)


class RegisterForm(forms.Form):
    email = forms.EmailField(label="ایمیل")
    full_name = forms.CharField(label="نام کامل", required=True)
    phone = forms.CharField(label="شماره تلفن", required=False)
    password1 = forms.CharField(label="رمز عبور", widget=forms.PasswordInput)
    password2 = forms.CharField(label="تکرار رمز عبور", widget=forms.PasswordInput)

    def clean_email(self):
        email = self.cleaned_data["email"]
        if User.objects.filter(email=email).exists():
            raise ValidationError(EMAIL_ALREADY_EXISTS)
        return email

    def clean_password1(self):
        password1 = self.cleaned_data.get("password1")
        if password1:
            try:
                validate_password(password1)
            except ValidationError as exc:
                raise ValidationError(list(exc.messages))
        return password1

    def clean(self):
        cleaned_data = super().clean()
        password1 = cleaned_data.get("password1")
        password2 = cleaned_data.get("password2")
        if password1 and password2 and password1 != password2:
            self.add_error("password2", "رمز عبور و تکرار آن برابر نیستند.")
        return cleaned_data


class BookingConfirmForm(forms.Form):
    start = forms.CharField(widget=forms.HiddenInput())
    note = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 3}))