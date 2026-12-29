from django import forms
from django.contrib.admin.forms import AdminAuthenticationForm
from django.contrib.auth.forms import PasswordResetForm

from .models import Contact, Order, PaymentAttempt, Review, StockMovement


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


class ReviewAdminForm(forms.ModelForm):
    confirm_reply = forms.BooleanField(label="Xác nhận dùng lại phản hồi cũ", required=False)

    class Meta:
        model = Review
        fields = ("reply", "is_visible")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.instance.reply_pending:
            self.fields.pop("confirm_reply", None)


class ContactAdminForm(forms.ModelForm):
    send_reply = forms.BooleanField(label="Gửi nội dung phản hồi qua email sau khi lưu", required=False)

    class Meta:
        model = Contact
        fields = ("contacted", "order", "assigned_to", "follow_up", "message_admin", "reply")

    def clean(self):
        data = super().clean()
        order = data.get("order")
        if order and self.instance.customer_id and order.customer_id != self.instance.customer_id:
            self.add_error("order", "Hãy chọn đơn của đúng tài khoản gửi liên hệ.")
        if data.get("send_reply") and not data.get("reply"):
            self.add_error("reply", "Hãy nhập nội dung gửi khách.")
        return data


class PaymentReviewForm(forms.ModelForm):
    class Meta:
        model = PaymentAttempt
        fields = ("assigned_to", "review_memo", "review_note")

    def clean(self):
        data = super().clean()
        if not any(data.get(key) for key in self.Meta.fields):
            self.add_error("review_note", "Hãy phân công, ghi chú xử lý hoặc nhập kết luận đối soát.")
        return data


class OrderAdminForm(forms.ModelForm):
    notify_customer = forms.BooleanField(
        label="Gửi email thông báo trạng thái cho khách hàng",
        required=False,
        initial=False,
        help_text="Gửi khi đổi trạng thái, thông tin vận chuyển hoặc hẹn giao. Không kèm ghi chú nội bộ hay lý do hủy.",
    )

    class Meta:
        model = Order
        fields = ("status", "admin_note", "cancel_reason", "carrier", "tracking_code", "tracking_url", "expected_delivery",
                  "hold_return_stock")
        widgets = {"admin_note": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        current = self.instance.status
        allowed = (current, *self.instance.next_statuses(current))
        if self.instance.online_payment and not self.instance.paid_at:
            allowed = tuple(key for key in allowed if key not in ("delivery", "finish"))
        if "status" in self.fields:
            self.fields["status"].widget.choices = [
                (key, name) for key, name in self.fields["status"].choices if key in allowed
            ]
            if "paid_return" in allowed:
                self.fields["status"].help_text = (
                    "Có thể giao lại sau khi giao chưa thành công. Chỉ xác nhận nhận lại khi đã kiểm tra hàng. "
                    "Hệ thống hoàn kho và đưa đơn vào danh sách chờ hoàn tiền."
                )
            if current == "delivery" and "returned" in allowed:
                self.fields["status"].help_text = (
                    "Chọn Giao thành công khi đã thu đủ tiền COD. "
                    "Chọn Chờ xử lý nếu cần giao lại. Chỉ xác nhận nhận lại khi đã kiểm tra hàng để hoàn kho."
                )
        if "hold_return_stock" in self.fields and (current not in ("delivery", "failed_delivery") or self.instance.is_test):
            self.fields["hold_return_stock"].disabled = True
        if "cancel_reason" in self.fields:
            reason = self.fields["cancel_reason"]
            reason.disabled = "cancel" not in allowed or current == "cancel"
            if not reason.disabled:
                reason.help_text = "Bắt buộc khi chọn Đã hủy. Chỉ dùng nội bộ."
        if "notify_customer" in self.fields and (
            not self.instance.next_statuses(current) or not self.instance.email or self.instance.is_test
        ):
            self.fields["notify_customer"].disabled = True

    def clean_hold_return_stock(self):
        value = self.cleaned_data["hold_return_stock"]
        if value and self.cleaned_data.get("status") not in ("returned", "paid_return"):
            raise forms.ValidationError("Chỉ tách hàng khi đã nhận lại kiện giao thất bại.")
        return value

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
