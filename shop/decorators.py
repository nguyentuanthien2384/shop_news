from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied

from .forms import is_customer


def customer_required(view):
    @login_required
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not is_customer(request.user):
            raise PermissionDenied
        return view(request, *args, **kwargs)

    return wrapper
