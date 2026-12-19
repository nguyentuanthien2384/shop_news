from django import forms
from django.contrib.auth.forms import AuthenticationForm, PasswordResetForm, UserCreationForm

from .models import Contact, Order


class CheckoutForm(forms.ModelForm):
    class Meta:
        model = Order
        fields = ("name", "email", "phone", "address")


class ContactForm(forms.ModelForm):
    class Meta:
        model = Contact
        fields = ("name", "email", "phone", "message")


def is_customer(user):
    return user.is_active and not user.is_staff and not user.is_superuser


class CustomerLoginForm(AuthenticationForm):
    error_messages = {
        **AuthenticationForm.error_messages,
        "invalid_login": "Tên đăng nhập hoặc mật khẩu chưa đúng.",
    }

    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if not is_customer(user):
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


class CustomerPasswordResetForm(PasswordResetForm):
    def get_users(self, email):
        return (user for user in super().get_users(email) if is_customer(user))
