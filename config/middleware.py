from django.http import HttpResponseForbidden


def local_only(get_response):
    def middleware(request):
        if request.META.get("REMOTE_ADDR") != "127.0.0.1":
            return HttpResponseForbidden()
        return get_response(request)

    return middleware
