from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged
from odoo.tests.common import new_test_user


@tagged("post_install", "-at_install")
class TestTimesheetControls(TransactionCase):
    """Verify task-stage and planned-hour timesheet controls."""

    @classmethod
    def setUpClass(cls):
        """Create users, stages, a project, and controlled tasks."""
        super().setUpClass()
        cls.tech_lead = new_test_user(
            cls.env,
            login="hours_tech_lead",
            groups=(
                "project.group_project_user,"
                "hr_timesheet.group_hr_timesheet_user"
            ),
        )
        cls.worker = new_test_user(
            cls.env,
            login="hours_worker",
            groups=(
                "project.group_project_user,"
                "hr_timesheet.group_hr_timesheet_user,hr.group_hr_user"
            ),
        )
        cls.approver = new_test_user(
            cls.env,
            login="hours_approver",
            groups=(
                "project.group_project_user,"
                "hr_timesheet.group_hr_timesheet_user,"
                "project_hours_request.group_project_hours_request_contratos"
            ),
        )
        cls.employee = cls.env["hr.employee"].create({
            "name": "Hours Worker",
            "user_id": cls.worker.id,
        })
        cls.project = cls.env["project.project"].create({
            "name": "Timesheet Controls",
            "allow_timesheets": True,
            "privacy_visibility": "employees",
            "technical_leader_id": cls.tech_lead.id,
        })
        cls.pending_stage = cls._create_stage("Pendiente", "pending")
        cls.dev_stage = cls._create_stage("Desarrollo", "development")
        cls.staging_stage = cls._create_stage("Deploy Staging", "deploy")
        cls.production_stage = cls._create_stage(
            "Deploy Producción",
            "deploy",
        )
        cls.test_stage = cls._create_stage("Pruebas", "functional_test")
        cls.functional_stage = cls.env["project.task.type"].create({
            "name": "Gestión funcional",
            "timesheet_stage_type": "unrestricted",
            "task_type_scope": "functional",
            "project_ids": [(6, 0, cls.project.ids)],
        })
        cls.done_stage = cls._create_stage("Finalizada", "done")
        cls.task = cls.env["project.task"].with_user(cls.tech_lead).create({
            "name": "Development card",
            "description": "Context and development acceptance criteria.",
            "project_id": cls.project.id,
            "stage_id": cls.dev_stage.id,
            "task_type": "development",
            "estimated_dev_hours": 2.0,
            "estimated_deploy_hours": 1.0,
            "estimated_functional_test_hours": 1.0,
            "margin_hours": 1.0,
        })

    @classmethod
    def _create_stage(cls, name, stage_type):
        """Create a stage explicitly classified for timesheet controls."""
        return cls.env["project.task.type"].create({
            "name": name,
            "timesheet_stage_type": stage_type,
            "task_type_scope": "development",
            "workflow_allow_technical_leader": True,
            "project_ids": [(6, 0, cls.project.ids)],
        })

    def _create_timesheet(self, task, hours):
        """Create a worker timesheet line on the supplied task."""
        values = {
            "name": "Controlled work",
            "project_id": self.project.id,
            "task_id": task.id,
            "employee_id": self.employee.id,
            "unit_amount": hours,
        }
        if "hour_type_id" in self.env["account.analytic.line"]._fields:
            values.update({
                "hour_type_id": self.env.ref(
                    "timesheet_activity_management.hour_type_management"
                ).id,
                "activity_date": fields.Date.today(),
            })
        return self.env["account.analytic.line"].with_user(
            self.worker
        ).create(values)

    def test_pending_and_done_stages_block_timesheets(self):
        """Pending and finalized tasks reject new timesheet lines."""
        self.task.stage_id = self.pending_stage
        with self.assertRaises(UserError):
            self._create_timesheet(self.task, 0.5)

    def test_uat_configuration_repairs_functional_stage_on_upgrade(
        self,
    ) -> None:
        """The upgrade helper fixes UAT scope without resetting its workflow."""
        stage = self.env.ref("project_task_type_workflow.stage_uat_cliente")
        preserved_fields = [
            "name", "sequence", "fold", "project_ids",
            "workflow_allow_functional",
        ]
        previous = stage.read(preserved_fields)[0]
        stage.write({
            "task_type_scope": "functional",
            "timesheet_stage_type": "unrestricted",
        })
        self.env["project.task.type"].configure_uat_stage()
        self.assertEqual(stage.task_type_scope, "development")
        self.assertEqual(stage.timesheet_stage_type, "uat_support")
        self.assertEqual(stage.read(preserved_fields)[0], previous)
        self.env["project.task.type"].configure_uat_stage()
        self.assertEqual(stage.task_type_scope, "development")
        self.assertEqual(stage.timesheet_stage_type, "uat_support")

    def test_uat_has_its_own_cap_even_with_global_hours(self) -> None:
        """A global budget and unused margin never expand the UAT cupo."""
        self.task = self.task.sudo()
        stage = self._create_stage("UAT Cliente", "automatic")
        self.assertEqual(stage.get_timesheet_stage_type(), "uat_support")
        self.task.write({
            "stage_id": stage.id,
            "estimated_uat_support_hours": 2.0,
            "hours_cap": 20.0,
            "margin_hours": 10.0,
        })
        line = self._create_timesheet(self.task, 2.0)
        self.assertEqual(line.timesheet_segment, "uat_support")
        self.assertEqual(self.task._get_consumed_hours("development"), 0)
        self.assertEqual(self.task._get_consumed_hours("functional_test"), 0)
        with self.assertRaises(UserError), self.env.cr.savepoint():
            self._create_timesheet(self.task, 0.5)
        with self.assertRaises(UserError), self.env.cr.savepoint():
            self.task.estimated_uat_support_hours = 1.0
        with self.assertRaises(UserError), self.env.cr.savepoint():
            line.write({"timesheet_segment": "development"})
        self.task.stage_id = self.dev_stage
        self.assertEqual(line.timesheet_segment, "uat_support")

    def test_uat_cupo_is_not_overwritten_by_children(self) -> None:
        """Parent aggregation preserves the independent UAT allocation."""
        self.task = self.task.sudo()
        self.task.estimated_uat_support_hours = 2.0
        self.task.copy({"parent_id": self.task.id})
        self.assertEqual(self.task.estimated_uat_support_hours, 2.0)

    def test_uat_cupo_requires_pm(self) -> None:
        """The technical lead cannot grant UAT hours instead of the PM."""
        with self.assertRaises(UserError), self.env.cr.savepoint():
            self.task.with_user(self.tech_lead).write({
                "estimated_uat_support_hours": 1.0,
            })
        with self.assertRaises(UserError), self.env.cr.savepoint():
            self.task.with_user(self.tech_lead).with_context(
                skip_estimated_hours_editor_check=True,
            ).write({"estimated_uat_support_hours": 1.0})

    def test_request_wizard_opens_when_task_has_no_stage(self):
        """A missing task stage leaves the request segment unselected."""
        task = self.task.copy({"stage_id": False})

        action = task.action_open_hours_request_wizard()

        self.assertFalse(action["context"]["default_segment"])
        self.assertEqual(
            action["res_model"],
            "project.task.hours.request.wizard",
        )

        self.task.stage_id = self.dev_stage
        self._create_timesheet(self.task, 0.5)
        self.task.stage_id = self.done_stage
        with self.assertRaises(UserError):
            self._create_timesheet(self.task, 0.5)

    def test_additional_hours_request_only_from_parent_task(self):
        """Subtasks cannot open or create additional-hours requests."""
        subtask = self.env["project.task"].with_user(
            self.tech_lead
        ).create({
            "name": "Development subtask",
            "description": "Child task used to verify request blocking.",
            "project_id": self.project.id,
            "parent_id": self.task.id,
            "stage_id": self.dev_stage.id,
            "task_type": "development",
            "estimated_dev_hours": 1.0,
            "margin_hours": 1.0,
        })

        with self.assertRaises(UserError):
            subtask.action_open_hours_request_wizard()
        with self.assertRaises(UserError):
            self.env["project.task.hours.request"].create({
                "task_id": subtask.id,
                "segment": "development",
                "requested_hours": 0.5,
                "reason": "Subtask request must be blocked",
            })

    def test_parent_estimates_are_sum_of_subtasks(self):
        """Parent estimate and margin fields follow their subtask totals."""
        first_subtask = self.env["project.task"].with_user(
            self.tech_lead
        ).create({
            "name": "First development subtask",
            "description": "First child task with controlled estimates.",
            "project_id": self.project.id,
            "parent_id": self.task.id,
            "stage_id": self.dev_stage.id,
            "task_type": "development",
            "estimated_dev_hours": 1.0,
            "estimated_deploy_hours": 0.5,
            "estimated_functional_test_hours": 0.25,
            "margin_hours": 0.75,
        })
        self.env["project.task"].with_user(self.tech_lead).create({
            "name": "Second development subtask",
            "description": "Second child task with controlled estimates.",
            "project_id": self.project.id,
            "parent_id": self.task.id,
            "stage_id": self.dev_stage.id,
            "task_type": "development",
            "estimated_dev_hours": 2.0,
            "estimated_deploy_hours": 1.5,
            "estimated_functional_test_hours": 1.25,
            "margin_hours": 0.25,
        })

        self.assertEqual(self.task.estimated_dev_hours, 3.0)
        self.assertEqual(self.task.estimated_deploy_hours, 2.0)
        self.assertEqual(self.task.estimated_functional_test_hours, 1.5)
        self.assertEqual(self.task.margin_hours, 1.0)

        first_subtask.estimated_dev_hours = 4.0
        self.assertEqual(self.task.estimated_dev_hours, 6.0)

    def test_development_cap_requires_approved_margin(self):
        """Only approved segment margin permits work above its planned cap."""
        self._create_timesheet(self.task, 2.0)
        with self.assertRaises(UserError):
            self._create_timesheet(self.task, 0.5)

        request = self.env["project.task.hours.request"].create({
            "task_id": self.task.id,
            "segment": "development",
            "requested_hours": 0.5,
            "reason": "Additional correction",
        })
        with self.assertRaises(UserError):
            self._create_timesheet(self.task, 0.5)
        request.with_user(self.approver).action_approve()
        self._create_timesheet(self.task, 0.5)

    def test_global_cap_request_uses_total_hours_not_planned_hours(self):
        """A zero planned-hour task requests at its configured global cap."""
        task = self.env["project.task"].with_user(self.tech_lead).create({
            "name": "Non-sale project task",
            "description": "Task with a global hours cap and no sales order.",
            "project_id": self.project.id,
            "stage_id": self.dev_stage.id,
            "task_type": "development",
            "planned_hours": 0.0,
            "hours_cap": 1.0,
        })
        self._create_timesheet(task, 0.5)
        with self.assertRaises(UserError):
            self.env["project.task.hours.request"].create({
                "task_id": task.id,
                "requested_hours": 1.0,
                "reason": "Still below the global cap",
            })
        self._create_timesheet(task, 0.5)

        request = self.env["project.task.hours.request"].create({
            "task_id": task.id,
            "requested_hours": 1.0,
            "reason": "Global cap exhausted",
        })
        self.assertTrue(request.global_cap_request)
        request.with_user(self.approver).action_approve()
        self._create_timesheet(task, 1.0)
        self.assertEqual(task._get_total_consumed_hours(), 2.0)

    def test_global_cap_request_supports_functional_tasks(self):
        """Functional roots can request from zero without a segment."""
        task = self.env["project.task"].with_user(self.tech_lead).create({
            "name": "Functional work",
            "description": "Functional task with its own global hour cap.",
            "project_id": self.project.id,
            "stage_id": self.functional_stage.id,
            "task_type": "functional",
            "planned_hours": 0.0,
            "hours_cap": 0.0,
        })
        self.assertTrue(task.can_request_additional_hours)
        task.action_open_hours_request_wizard()
        with self.assertRaises(UserError):
            self._create_timesheet(task, 0.5)

        request = self.env["project.task.hours.request"].create({
            "task_id": task.id,
            "requested_hours": 1.0,
            "reason": "Functional cap exhausted",
        })
        self.assertFalse(request.segment)
        request.with_user(self.approver).action_approve()
        line = self._create_timesheet(task, 1.0)
        self.assertFalse(line.timesheet_segment)

    def test_global_cap_consumption_includes_descendant_tasks(self):
        """The root request threshold includes hours booked on its children."""
        root = self.env["project.task"].with_user(self.tech_lead).create({
            "name": "Root with cap",
            "description": "Root task for a tree-wide cap test.",
            "project_id": self.project.id,
            "stage_id": self.dev_stage.id,
            "task_type": "development",
            "hours_cap": 1.0,
        })
        child = self.env["project.task"].with_user(self.tech_lead).create({
            "name": "Child work",
            "description": "Child task contributes to the root cap.",
            "project_id": self.project.id,
            "parent_id": root.id,
            "stage_id": self.dev_stage.id,
            "task_type": "development",
        })
        self._create_timesheet(child, 1.0)

        request = self.env["project.task.hours.request"].create({
            "task_id": root.id,
            "requested_hours": 1.0,
            "reason": "Root and child hours reached the cap",
        })
        self.assertTrue(request.global_cap_request)

    def test_request_workflow_and_margin_are_protected(self):
        """Direct approval and authorization above margin are rejected."""
        self._create_timesheet(self.task, 2.0)
        request = self.env["project.task.hours.request"].create({
            "task_id": self.task.id,
            "segment": "development",
            "requested_hours": 1.5,
            "reason": "Too many additional hours",
        })
        with self.assertRaises(UserError):
            request.write({"state": "approved"})
        with self.assertRaises(UserError):
            request.with_user(self.approver).action_approve()

    def test_deploy_stages_share_one_cap(self):
        """Staging and production consume the same planned field."""
        self.task.stage_id = self.staging_stage
        staging_line = self._create_timesheet(self.task, 0.5)
        self.task.stage_id = self.production_stage
        production_line = self._create_timesheet(self.task, 0.5)

        self.assertEqual(staging_line.timesheet_segment, "deploy")
        self.assertEqual(production_line.timesheet_segment, "deploy")
        with self.assertRaises(UserError):
            self._create_timesheet(self.task, 0.5)

    def test_only_technical_leader_edits_estimates(self):
        """A project member cannot change controlled estimate fields."""
        with self.assertRaises(UserError):
            self.task.with_user(self.worker).estimated_dev_hours = 3.0
        self.task.with_user(self.tech_lead).estimated_dev_hours = 3.0
        self.assertEqual(self.task.estimated_dev_hours, 3.0)

    def test_only_pm_edits_functional_test_hours(self):
        """Functional-test estimates belong to the PM, not the tech lead."""
        self.project.user_id = self.approver
        with self.assertRaises(UserError):
            self.task.with_user(
                self.tech_lead
            ).estimated_functional_test_hours = 3.0
        self.task.with_user(
            self.approver
        ).estimated_functional_test_hours = 3.0
        self.assertEqual(self.task.estimated_functional_test_hours, 3.0)
        with self.assertRaises(UserError):
            self.task.with_user(self.approver).estimated_dev_hours = 5.0

    def test_pending_named_stage_blocks_even_without_control(self):
        """A 'Pendiente' stage blocks functional parent and child tasks."""
        pending = self.env["project.task.type"].create({
            "name": "Pendiente",
            "timesheet_stage_type": "unrestricted",
            "task_type_scope": "functional",
            "project_ids": [(6, 0, self.project.ids)],
        })
        parent = self.env["project.task"].create({
            "name": "Functional parent",
            "description": "Pending functional parent task.",
            "project_id": self.project.id,
            "stage_id": pending.id,
            "task_type": "functional",
            "hours_cap": 5.0,
        })
        child = self.env["project.task"].create({
            "name": "Functional child",
            "description": "Pending functional child task.",
            "project_id": self.project.id,
            "parent_id": parent.id,
            "stage_id": pending.id,
            "task_type": "functional",
        })
        for task in (parent, child):
            with self.assertRaises(UserError):
                self._create_timesheet(task, 0.5)

    def test_functional_cap_applies_after_non_margin_approval(self):
        """Older non-margin approvals must not disable the global cap."""
        root = self.env["project.task"].create({
            "name": "Functional capped root",
            "description": "Functional task with a one-hour cap.",
            "project_id": self.project.id,
            "stage_id": self.functional_stage.id,
            "task_type": "functional",
            "hours_cap": 0.0,
        })
        child = self.env["project.task"].create({
            "name": "Functional capped child",
            "description": "Child consuming the root cap.",
            "project_id": self.project.id,
            "parent_id": root.id,
            "stage_id": self.functional_stage.id,
            "task_type": "functional",
        })
        self.env["project.task.hours.request"].create({
            "task_id": root.id,
            "requested_hours": 1.0,
            "reason": "Initial approval",
        }).with_context(hours_request_workflow=True).write({
            "state": "approved",
            "global_cap_request": False,
        })
        root.hours_cap = 1.0
        with self.assertRaises(UserError):
            self._create_timesheet(root, 3.0)
        with self.assertRaises(UserError):
            self._create_timesheet(child, 3.0)
        self._create_timesheet(child, 1.0)

    def test_task_without_consumed_hours_cannot_be_finalized(self):
        """Finalization requires a positive timesheet balance."""
        empty_task = self.env["project.task"].create({
            "name": "Empty task",
            "description": "Task used to verify finalization controls.",
            "project_id": self.project.id,
            "stage_id": self.dev_stage.id,
        })
        with self.assertRaises(UserError):
            empty_task.stage_id = self.done_stage

        self._create_timesheet(self.task, 0.5)
        self.task.stage_id = self.done_stage
        self.assertEqual(self.task.stage_id, self.done_stage)
    def test_margin_requests_never_become_global_cap_requests(self):
        """Margin approvals keep the cap and stay within the shared Margin."""
        self._create_timesheet(self.task, 2.0)
        first = self.env["project.task.hours.request"].create({
            "task_id": self.task.id,
            "segment": "development",
            "requested_hours": 0.5,
            "reason": "Development margin",
        })
        first.with_user(self.approver).action_approve()
        self.assertTrue(first.margin_authorization)
        self.assertEqual(self.task.hours_cap, 0.0)

        self.task.stage_id = self.staging_stage
        self._create_timesheet(self.task, 1.0)
        second = self.env["project.task.hours.request"].create({
            "task_id": self.task.id,
            "segment": "deploy",
            "requested_hours": 0.5,
            "reason": "Deploy margin",
        })
        self.assertTrue(second.margin_authorization)
        self.assertFalse(second.global_cap_request)
        # A pending margin request does not block the other segments.
        self.task.stage_id = self.test_stage
        self._create_timesheet(self.task, 0.5)
        second.with_user(self.approver).action_approve()
        self.assertEqual(self.task.hours_cap, 0.0)
        self.task.stage_id = self.staging_stage
        self._create_timesheet(self.task, 0.5)

        third = self.env["project.task.hours.request"].create({
            "task_id": self.task.id,
            "segment": "deploy",
            "requested_hours": 0.1,
            "reason": "Above the shared margin",
        })
        with self.assertRaises(UserError):
            third.with_user(self.approver).action_approve()

    def test_deploy_label_and_development_flag(self):
        """Messages say Deploy and the legacy flag follows the task type."""
        self.assertEqual(self.task._get_segment_label("deploy"), "Deploy")
        self.assertTrue(self.task.development_card)
        functional = self.env["project.task"].create({
            "name": "Functional task",
            "description": "Functional task without segment caps.",
            "project_id": self.project.id,
            "stage_id": self.functional_stage.id,
            "task_type": "functional",
        })
        self.assertFalse(functional.development_card)
