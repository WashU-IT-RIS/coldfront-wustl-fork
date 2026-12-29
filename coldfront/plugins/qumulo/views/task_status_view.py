from coldfront.core.user.models import User

from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import HttpResponse, HttpRequest
from django.template import loader
from django.views.generic import TemplateView
from django_q.models import Task

import json

class TaskStatusView(LoginRequiredMixin, TemplateView):
    template_name = "task_status.html"

    def get(self, request: HttpRequest, *args, **kwargs):
        self.found_tasks = []
        template = loader.get_template(self.template_name)
        tasks_module = 'coldfront.plugins.qumulo.tasks.'
        reset_function = 'reset_allocation_acls'
        add_members_function = 'addMembersToADGroup'
        self.function_map = {
            tasks_module + reset_function: 'Reset ACLs',
            tasks_module + add_members_function: 'Add AD Group Members'
        }
        request_user = self.request.user.username
        for task in (
            Task
                .objects
                .filter(func__in=self.function_map.keys())
                .order_by('started')
        ):
            if task.func.endswith(reset_function):
                try:
                    task_user = getattr(task, 'args')[0].split('@')[0]
                except Exception:
                    task_user = False
                if task_user:
                    if task_user == request_user:
                        self.found_tasks.append(task)
            else:
                if len(task.args) >= 4:
                    if type(task.args[3]) == type(int()):
                        task_user = User.objects.get(id=task.args[3])
                        if task_user:
                            if task_user.username == request_user:
                                self.found_tasks.append(task)

        return HttpResponse(
            template.render(
                {
                    'found_tasks': self.build_task_report(),
                    'request_user': request_user
                },
                request
            )
        )

    def _reset_acl_parameter_handler(self, task: Task):
        try:
            allocation_id = task.args[1].pk
        except Exception:
            allocation_id = 'N/A'
        try:
            reset_subs = task.args[2]
        except Exception:
            reset_subs = 'N/A'
        return (
            'Allocation: '
            f'<a href="/qumulo/allocation/{allocation_id}/">'
            f'{allocation_id}</a>, '
            f'Reset Sub-allocations: {reset_subs}'
        )

    def _ad_group_members_parameter_handler(self, task: Task):
        members = task.args[0]
        acl_allocation = task.args[1]
        allocation_anchor = (
            f'<a href="/allocation/{acl_allocation.pk}/">'
            f'{str(acl_allocation)}'
            '</a>'
        )
        return (
            f'Members: {", ".join(members)}, '
            f'ACL Allocation: {allocation_anchor}'
        )

    def build_task_report(self):
        task_report = []
        for task in self.found_tasks:
            task_data = {
                'type': self.function_map[task.func],
                'success': str(task.success),
                'start_time': (
                    f'{task.started.month:02d}/'
                    f'{task.started.day:02d}/'
                    f'{task.started.year:04d} '
                    f'{task.started.hour:02d}:'
                    f'{task.started.minute:02d}:'
                    f'{task.started.second:02d}'
                ),
                'end_time': (
                    f'{task.stopped.month:02d}/'
                    f'{task.stopped.day:02d}/'
                    f'{task.stopped.year:04d} '
                    f'{task.stopped.hour:02d}:'
                    f'{task.stopped.minute:02d}:'
                    f'{task.stopped.second:02d}'
                )
            }
            if task_data['type'] == 'Reset ACLs':
                task_data['parameters'] = self._reset_acl_parameter_handler(task)
            else:
                task_data['parameters'] = self._ad_group_members_parameter_handler(
                    task
                )
            task_report.append(task_data)
        return task_report
