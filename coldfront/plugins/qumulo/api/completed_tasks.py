from coldfront.core.allocation.models import Allocation

from django.core import serializers
from django.http import JsonResponse, HttpRequest, HttpResponseBadRequest
from django.views import View
from django.contrib.auth.mixins import LoginRequiredMixin
from django_q.models import Task


class CompletedTasks(LoginRequiredMixin, View):
    def get(self, request: HttpRequest, *args, **kwargs):
        if function_name := request.GET.get('function'):
            return JsonResponse(
                self._process_task_queryset(
                    Task.objects.filter(func=function_name)
                )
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
                self._process_task_queryset(
                    Task.objects.filter(success=success_bool)
                )
            )
        elif group_name := request.GET.get('group'):
            return JsonResponse(
                self._process_task_queryset(
                    Task.objects.filter(group=group_name)
                )
            )
        return JsonResponse(self._process_task_queryset(Task.objects.all()))

    def _allocation_to_dict(self, allocation):
        return ({
            'argument_type': str(type(allocation)),
            'name': str(allocation),
            'pk': allocation.pk,
            'project_id': allocation.project_id,
            'created': str(allocation.created),
            'modified': str(allocation.modified),
        })

    def _handle_args(self, args):
        return_list = []
        for arg in args:
            if type(arg) == type(''):
                return_list.append(arg)
            elif type(arg) == type(Allocation()):
                return_list.append(self._allocation_to_dict(arg))
            elif type(arg) in [type(bool()), type(int()), type(float())]:
                return_list.append(str(arg))
        return return_list

    def _handle_kwargs(self, kwargs):
        return_dict = {}
        for key, val in kwargs.items():
            if type(val) == type(''):
                return_dict[key] = val
            elif type(val) == type(Allocation()):
                return_dict[key] = self._allocation_to_dict(val)
            elif type(arg) in [type(bool()), type(int()), type(float())]:
                return_list.append(str(arg))
        return return_dict

    def _process_task_queryset(self, qset):
        return_dict = {
            'success': True,
            'data': []
        }
        for task in qset:
            task_data = {
                'name': task.name,
                'function': task.func,
                'success': task.success,
                'started': str(task.started),
                'stopped': str(task.stopped),
                'result': task.result,
                'args': self._handle_args(task.args),
                'kwargs': self._handle_kwargs(task.kwargs)
            }
            return_dict['data'].append(task_data)
        return return_dict
