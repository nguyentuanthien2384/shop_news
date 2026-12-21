from django.urls import reverse


def checkout_data(client, **data):
    """Dùng đúng hai trường ẩn từ bước khách xem lại đơn."""
    page = client.get(reverse("shop:checkout"))
    return {
        "checkout_token": page.context["checkout_token"],
        "expected_total": str(page.context["totals"]["total"]),
        **data,
    }
