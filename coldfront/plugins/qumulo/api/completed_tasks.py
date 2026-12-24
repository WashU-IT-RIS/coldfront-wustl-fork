from django.core import serializers
from django.http import JsonResponse, HttpRequest, HttpResponseBadRequest
from django.views import View
from django.contrib.auth.mixins import LoginRequiredMixin
from django_q.models import Task


class CompletedTasks(LoginRequiredMixin, View):
    def get(self, request: HttpRequest, *args, **kwargs):
        if function_name := request.GET.get('function'):
            return JsonResponse(
                serializers.serialize(
                    "json",
                    Task.objects.filter(func=function_name)
                ),
                safe=False
            )
        elif success_value := request.GET.get('success'):
            lower = success_value.lower()
            if lower not in ['false', 'true']:
                return JsonResponse(
                    {
                        'error': True,
                        'message': f'Invalid success parameter: {success_value}'
                    },
                    status=400
                )
            success_bool = True if lower == 'true' else False
            return JsonResponse(
                serializers.serialize(
                    "json",
                    Task.objects.filter(success=success_bool)
                ),
                safe=False
            )
        elif group_name := request.GET.get('group'):
            return JsonResponse(
                serializers.serialize(
                    "json",
                    Task.objects.filter(group=group_name),
                ),
                safe=False
            )
        return JsonResponse(
            serializers.serialize(
                "json",
                Task.objects.all()
            ),
            safe=False
        )
