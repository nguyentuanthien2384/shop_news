import os
import uuid


def get_file_path(instance, filename):
    ext = filename.split(".")[-1]
    filename = "%s.%s" % (uuid.uuid4(), ext)
    return os.path.join("news/images/article/", filename)


def get_skip_slug_article(request):
    if request.resolver_match:
        return request.resolver_match.kwargs.get("article_slug")
