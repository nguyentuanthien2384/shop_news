from django import forms
from django.contrib.auth.forms import AuthenticationForm, PasswordResetForm, UserCreationForm

from mysite.forms import AdminImageField

from .models import Contact, CustomerProfile, Order, ReturnRequest, Review


class ReturnForm(forms.ModelForm):
    photo = AdminImageField(label="Ảnh minh chứng (nếu có)", required=False)

    class Meta:
        model = ReturnRequest
        fields = ("item", "quantity", "resolution", "reason", "photo")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["item"].required = True
        order = self.instance.order
        remaining = order.returnable_quantities()
        self.fields["item"].queryset = order.orderitem_set.filter(pk__in=remaining).select_related("product")
        self.fields["item"].label_from_instance = lambda line: f"Còn {remaining[line.pk]} cây · {line.display_name}"
        self.fields["item"].empty_label = "Chọn cây"
        self.fields["resolution"].choices = [("", "Chọn cách xử lý"), *ReturnRequest._meta.get_field("resolution").choices]
        if not any(line.remaining_refund for line, count in order.returnable_items):
            self.fields["resolution"].choices = [("exchange", "Đổi cây")]
        self.fields["reason"].widget.attrs["rows"] = 4
        self.fields["item"].help_text = ""


class ReviewForm(forms.ModelForm):
    class Meta:
        model = Review
        fields = ("rating", "comment")
        labels = {"rating": "Số sao", "comment": "Nhận xét (không bắt buộc)"}
        widgets = {"comment": forms.Textarea(attrs={"rows": 3})}


class CustomerDetailsForm(forms.ModelForm):
    def clean_phone(self):
        phone = self.cleaned_data["phone"]
        digits = phone.removeprefix("+").replace(" ", "").replace("-", "").replace(".", "")
        if phone and (not digits.isascii() or not digits.isdecimal() or not 8 <= len(digits) <= 15):
            raise forms.ValidationError("Vui lòng nhập số điện thoại hợp lệ.")
        return phone


class CheckoutForm(CustomerDetailsForm):
    address = forms.CharField(label="Địa chỉ giao hàng", max_length=500, widget=forms.Textarea(
        attrs={"rows": 3, "autocomplete": "street-address", "placeholder": "Số nhà, tên đường, phường/xã, tỉnh/thành phố"}
    ))

    class Meta:
        model = Order
        fields = ("name", "phone", "email", "address", "note")
        labels = {"name": "Họ và tên", "phone": "Số điện thoại", "note": "Ghi chú đơn hàng (không bắt buộc)"}
        widgets = {
            "name": forms.TextInput(attrs={"autocomplete": "name"}),
            "phone": forms.TextInput(attrs={"type": "tel", "autocomplete": "tel"}),
            "email": forms.EmailInput(attrs={"autocomplete": "email"}),
            "note": forms.Textarea(attrs={"rows": 2, "placeholder": "Ví dụ, vui lòng gọi trước khi giao cây."}),
        }


class ContactForm(CustomerDetailsForm):
    message = forms.CharField(
        label="Lời nhắn", max_length=2000,
        widget=forms.Textarea(attrs={
            "rows": 4, "placeholder": "Bạn định đặt cây ở đâu, chỗ đó có nắng lúc nào? Nếu cần hỗ trợ đơn hàng, hãy ghi thêm mã đơn nhé.",
        }),
    )

    class Meta:
        model = Contact
        fields = ("name", "phone", "email", "message")
        labels = {"name": "Họ và tên", "phone": "Số điện thoại"}
        widgets = {
            "name": forms.TextInput(attrs={"autocomplete": "name", "placeholder": "Tên của bạn"}),
            "phone": forms.TextInput(attrs={"type": "tel", "autocomplete": "tel", "placeholder": "Số liên lạc"}),
            "email": forms.EmailInput(attrs={"autocomplete": "email", "placeholder": "ban@example.com"}),
        }


def is_customer(user):
    return user.is_active and not user.is_staff and not user.is_superuser


class CustomerProfileForm(CustomerDetailsForm):
    address = forms.CharField(
        label="Địa chỉ giao hàng", required=False, max_length=500,
        widget=forms.Textarea(attrs={"rows": 3, "autocomplete": "street-address"}),
    )

    class Meta:
        model = CustomerProfile
        fields = ("name", "phone", "address")
        labels = {"name": "Họ và tên", "phone": "Số điện thoại"}
        widgets = {
            "name": forms.TextInput(attrs={"autocomplete": "name"}),
            "phone": forms.TextInput(attrs={"type": "tel", "autocomplete": "tel"}),
        }


class CustomerLoginForm(AuthenticationForm):
    error_messages = {
        **AuthenticationForm.error_messages,
        "invalid_login": "Tên đăng nhập hoặc mật khẩu chưa đúng.",
    }

    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if not is_customer(user):
            raise self.get_invalid_login_error()


class RegistrationEmailForm(forms.Form):
    email = forms.EmailField(
        label="Email",
        max_length=254,
        widget=forms.EmailInput(attrs={"autocomplete": "email", "placeholder": "ban@example.com"}),
    )

    def clean_email(self):
        return self.cleaned_data["email"].lower()


class CustomerRegistrationForm(UserCreationForm):
    class Meta(UserCreationForm.Meta):
        fields = ("username",)
        help_texts = {"username": "Dùng chữ cái, chữ số hoặc các ký tự @ . + - _"}

    def __init__(self, *args, verified_email, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.email = verified_email


class CustomerPasswordResetForm(PasswordResetForm):
    def get_users(self, email):
        return (user for user in super().get_users(email) if is_customer(user))


class SubscriberForm(forms.Form):
    email = forms.EmailField(label="Email", max_length=254)


class StockAlertForm(forms.Form):
    email = forms.EmailField(label="Email nhận thông báo", max_length=254)
