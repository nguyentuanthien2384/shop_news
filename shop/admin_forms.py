from django import forms
from django.contrib.admin.forms import AdminAuthenticationForm
from django.contrib.auth.forms import PasswordResetForm

from .models import Order, StockMovement


class AdminLoginForm(AdminAuthenticationForm):
    error_messages = {
        **AdminAuthenticationForm.error_messages,
        "invalid_login": "Thông tin đăng nhập chưa đúng hoặc tài khoản không có quyền quản trị.",
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].widget.attrs.update(
            placeholder="Nhập tên đăng nhập", spellcheck="false", autocorrect="off",
        )
        self.fields["password"].widget.attrs["placeholder"] = "Nhập mật khẩu"


class AdminPasswordResetForm(PasswordResetForm):
    email = forms.EmailField(
        label="Email tài khoản quản trị",
        max_length=254,
        widget=forms.EmailInput(attrs={
            "autocomplete": "email", "placeholder": "Nhập địa chỉ email", "spellcheck": "false",
        }),
    )

    def get_users(self, email):
        return (user for user in super().get_users(email) if user.is_staff)


class OrderAdminForm(forms.ModelForm):
    notify_customer = forms.BooleanField(
        label="Gửi email thông báo trạng thái cho khách hàng",
        required=False,
        initial=False,
        help_text="Chỉ gửi khi trạng thái đơn thay đổi. Không kèm ghi chú nội bộ hay lý do hủy.",
    )

    class Meta:
        model = Order
        fields = ("status", "admin_note", "cancel_reason")
        widgets = {"admin_note": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        current = self.instance.status
        allowed = (current, *self.instance.next_statuses(current))
        if "status" in self.fields:
            self.fields["status"].widget.choices = [
                (key, name) for key, name in self.fields["status"].choices if key in allowed
            ]
            if current == "delivery" and "returned" in allowed:
                self.fields["status"].help_text = (
                    "Chọn Giao thành công khi đã thu đủ tiền COD. "
                    "Chỉ chọn Giao thất bại khi đã nhận lại hàng để hoàn kho."
                )
        if "cancel_reason" in self.fields:
            reason = self.fields["cancel_reason"]
            reason.disabled = "cancel" not in allowed or current == "cancel"
            if not reason.disabled:
                reason.help_text = "Bắt buộc khi chọn Đã hủy. Chỉ dùng nội bộ."
        if "notify_customer" in self.fields and (not self.instance.next_statuses(current) or not self.instance.email):
            self.fields["notify_customer"].disabled = True

    def clean_cancel_reason(self):
        reason = self.cleaned_data["cancel_reason"]
        if reason and not self.fields["cancel_reason"].disabled and self.cleaned_data.get("status") != "cancel":
            raise forms.ValidationError("Chỉ nhập lý do khi hủy đơn.")
        return reason


class StockForm(forms.Form):
    expected_stock = forms.IntegerField(required=False, min_value=0, widget=forms.HiddenInput)
    movement_type = forms.ChoiceField(label="Thao tác", choices=(
        (StockMovement.ADJUST, "Kiểm kê · nhập tổng số đang có"),
        (StockMovement.RECEIVE, "Nhập hàng · cộng thêm vào tồn hiện tại"),
    ))
    quantity = forms.IntegerField(label="Số lượng", min_value=0)
    note = forms.CharField(label="Lý do", max_length=500, widget=forms.Textarea(attrs={"rows": 3}))

    def __init__(self, *args, stock, **kwargs):
        super().__init__(*args, **kwargs)
        self.initial["expected_stock"] = stock
        if stock is None:
            self.fields["movement_type"].choices = [(StockMovement.ADJUST, "Kiểm kê lần đầu")]
            self.fields["quantity"].help_text = "Nhập số cây thực tế đang có, kể cả khi bằng 0."
        else:
            self.initial["movement_type"] = StockMovement.RECEIVE
