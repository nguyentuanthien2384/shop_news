from django.contrib.auth.views import LoginView, LogoutView

from shop.forms import CustomerLoginForm


class CustomerLoginView(LoginView):
    template_name = "shop/pages/account/login.html"
    authentication_form = CustomerLoginForm
    redirect_authenticated_user = True
    next_page = "shop:index"
    extra_context = {"title_page": "Đăng nhập"}


class CustomerLogoutView(LogoutView):
    next_page = "shop:index"
