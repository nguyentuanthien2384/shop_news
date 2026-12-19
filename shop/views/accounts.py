from django.contrib import messages
from django.contrib.auth.views import LoginView, LogoutView
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods

from shop.forms import CustomerLoginForm, CustomerRegistrationForm


@sensitive_post_parameters("password1", "password2")
@never_cache
@require_http_methods(["GET", "POST"])
def register(request):
    if request.user.is_authenticated:
        return redirect("shop:index")

    form = CustomerRegistrationForm(request.POST if request.method == "POST" else None)
    if form.is_valid():
        form.save()
        messages.success(request, "Đăng ký thành công. Bạn có thể đăng nhập ngay.")
        return redirect("shop:login")

    return render(
        request,
        "shop/pages/account/register.html",
        {"title_page": "Đăng ký", "form": form},
    )


class CustomerLoginView(LoginView):
    template_name = "shop/pages/account/login.html"
    authentication_form = CustomerLoginForm
    redirect_authenticated_user = True
    next_page = "shop:index"
    extra_context = {"title_page": "Đăng nhập"}


class CustomerLogoutView(LogoutView):
    next_page = "shop:index"
