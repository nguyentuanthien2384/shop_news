from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm

from .models import Contact, Order


class CheckoutForm(forms.ModelForm):
    class Meta:
        model = Order
        fields = ("name", "email", "phone", "address")


class ContactForm(forms.ModelForm):
    class Meta:
        model = Contact
        fields = ("name", "email", "phone", "message")


class CustomerLoginForm(AuthenticationForm):
    error_messages = {
        **AuthenticationForm.error_messages,
        "invalid_login": "Tên đăng nhập hoặc mật khẩu chưa đúng.",
    }

    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if user.is_staff or user.is_superuser:
            raise self.get_invalid_login_error()


class CustomerRegistrationForm(UserCreationForm):
    email = forms.EmailField(
        label="Email",
        max_length=254,
        widget=forms.EmailInput(attrs={"autocomplete": "email"}),
        help_text="Dùng để nhận liên kết đặt lại mật khẩu.",
    )

    class Meta(UserCreationForm.Meta):
        fields = ("username", "email")
        help_texts = {"username": "Dùng chữ cái, chữ số hoặc các ký tự @ . + - _"}

    def clean_email(self):
        email = self.cleaned_data["email"].lower()
        if self.Meta.model.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("Email này đã được sử dụng.")
        return email
