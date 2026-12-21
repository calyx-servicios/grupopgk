from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import TransactionCase, tagged
from odoo.tests.common import new_test_user


@tagged("post_install", "-at_install")
class TestConfigurationHierarchy(TransactionCase):
    """Check task depth, cascading caps, and timesheet allocation rules."""

    @classmethod
    def setUpClass(cls):
        """Create users, a project, stages, and a contracted root task."""
        super().setUpClass()
        cls.pm = new_test_user(
            cls.env,
            login="config_hierarchy_pm",
            groups="project.group_project_user,hr_timesheet.group_hr_timesheet_user",
        )
        cls.worker = new_test_user(
            cls.env,
            login="config_hierarchy_worker",
            groups=(
                "project.group_project_user,hr_timesheet.group_hr_timesheet_user,"
                "hr.group_hr_user"
            ),
        )
        cls.approver = new_test_user(
            cls.env,
            login="config_hierarchy_approver",
            groups=(
                "project.group_project_user,"
                "project_hours_request.group_project_hours_request_contratos"
            ),
        )
        cls.employee = cls.env["hr.employee"].create({
            "name": "Configuration Timesheet Worker",
            "user_id": cls.worker.id,
        })
        cls.project = cls.env["project.project"].create({
            "name": "Configuration Hierarchy",
            "allow_timesheets": True,
            "privacy_visibility": "employees",
            "user_id": cls.pm.id,
            "calyx_project_manager_id": cls.pm.id,
        })
        cls.functional_stage = cls.env["project.task.type"].create({
            "name": "Gestión funcional",
            "timesheet_stage_type": "unrestricted",
            "task_type_scope": "functional",
            "project_ids": [(6, 0, cls.project.ids)],
        })
        cls.done_stage = cls.env["project.task.type"].create({
            "name": "Finalizada",
            "timesheet_stage_type": "done",
            "project_ids": [(6, 0, cls.project.ids)],
        })
        cls.root = cls._create_task(
            "Bolsa de Configuraciones",
            is_calyx_sale_root=True,
            calyx_budget_hours=4.0,
            hours_cap=4.0,
        )

    @classmethod
    def _create_task(cls, name, **values):
        """Create a task with the project checklist's required description."""
        defaults = {
            "name": name,
            "description": "Task created by the hierarchy test suite.",
            "project_id": cls.project.id,
        }
        defaults.update(values)
        return cls.env["project.task"].create(defaults)

    def _create_branch(self, suffix, cap=1.0):
        """Create one module, level-three task, and functional child task."""
        module = self._create_task(
            "Módulo " + suffix,
            parent_id=self.root.id,
            hours_cap=cap,
        )
        activity = self._create_task(
            "Actividad " + suffix,
            parent_id=module.id,
            hours_cap=cap,
            task_type="functional",
            stage_id=self.functional_stage.id,
        )
        functional = self._create_task(
            "Subtarea funcional " + suffix,
            parent_id=activity.id,
            task_type="functional",
            stage_id=self.functional_stage.id,
        )
        return module, activity, functional

    def _create_timesheet(self, task, hours, user=None, employee=None):
        """Create a timesheet line on a hierarchy task, by default as worker."""
        values = {
            "name": "Functional configuration work",
            "project_id": self.project.id,
            "task_id": task.id,
            "employee_id": (employee or self.employee).id,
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
            user or self.worker
        ).create(values)

    def test_root_builds_four_levels_and_rejects_level_five(self):
        """The Calyx root accepts exactly three nested task levels."""
        module, activity, functional = self._create_branch("A", cap=1.0)

        self.assertEqual(self.root.config_level, 1)
        self.assertEqual(module.config_level, 2)
        self.assertEqual(activity.config_level, 3)
        self.assertEqual(functional.config_level, 4)
        with self.assertRaises(ValidationError):
            self._create_task("Forbidden fifth level", parent_id=functional.id)

    def test_level_two_and_three_caps_are_required_and_manager_gated(self):
        """Only the PM creates modules; levels 2 and 3 need a positive cap."""
        with self.assertRaises(AccessError):
            self.env["project.task"].with_user(self.worker).create({
                "name": "Unapproved module",
                "description": "A non-PM must not create a module.",
                "project_id": self.project.id,
                "parent_id": self.root.id,
                "hours_cap": 1.0,
            })
        with self.assertRaises(ValidationError):
            self._create_task("Módulo sin tope", parent_id=self.root.id)
        module = self._create_task(
            "Módulo B", parent_id=self.root.id, hours_cap=2.0,
        )
        with self.assertRaises(ValidationError):
            self._create_task("Actividad sin tope", parent_id=module.id)

    def test_children_caps_cascade_within_parent_cap(self):
        """Children caps add up to at most the parent cap on every level."""
        first = self._create_task(
            "Módulo 1", parent_id=self.root.id, hours_cap=2.0,
        )
        second = self._create_task(
            "Módulo 2", parent_id=self.root.id, hours_cap=2.0,
        )
        self.assertEqual(self.root.config_unallocated_hours, 0.0)
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            self._create_task(
                "Módulo 3", parent_id=self.root.id, hours_cap=1.0,
            )
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            second.with_user(self.pm).hours_cap = 3.0
        first.with_user(self.pm).hours_cap = 1.5
        self.assertEqual(self.root.config_unallocated_hours, 0.5)

        self._create_task(
            "Actividad 1", parent_id=first.id, hours_cap=1.0,
        )
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            self._create_task(
                "Actividad 2", parent_id=first.id, hours_cap=1.0,
            )
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            first.with_user(self.pm).hours_cap = 0.5

    def test_level_one_cap_is_not_editable(self):
        """The level-one cap comes from the sale order."""
        self.assertFalse(self.root.with_user(self.pm).config_can_edit_cap)
        with self.assertRaises(AccessError):
            self.root.with_user(self.pm).hours_cap = 5.0
        with self.assertRaises(AccessError):
            self.root.with_user(self.approver).hours_cap = 5.0

    def test_level_three_cap_editors_follow_task_type(self):
        """The project's Funcional edits level-3 caps only on functional tasks."""
        self.project.workflow_functional_ids = [(6, 0, self.worker.ids)]
        module = self._create_task(
            "Módulo F", parent_id=self.root.id, hours_cap=4.0,
        )
        functional = self.env["project.task"].with_user(self.worker).create({
            "name": "Actividad funcional",
            "description": "Created by the project's Funcional.",
            "project_id": self.project.id,
            "parent_id": module.id,
            "task_type": "functional",
            "stage_id": self.functional_stage.id,
            "hours_cap": 1.0,
        })
        self.assertTrue(functional.with_user(self.worker).config_can_edit_cap)
        functional.with_user(self.worker).hours_cap = 2.0
        self.assertEqual(functional.hours_cap, 2.0)
        with self.assertRaises(AccessError):
            module.with_user(self.worker).hours_cap = 3.0

        development = self._create_task(
            "Actividad desarrollo",
            parent_id=module.id,
            task_type="development",
            hours_cap=1.0,
        )
        self.assertFalse(
            development.with_user(self.worker).config_can_edit_cap
        )
        with self.assertRaises(AccessError):
            development.with_user(self.worker).hours_cap = 2.0
        development.with_user(self.pm).hours_cap = 2.0
        with self.assertRaises(AccessError):
            self.env["project.task"].with_user(self.worker).create({
                "name": "Actividad desarrollo del funcional",
                "description": "The Funcional cannot cap development work.",
                "project_id": self.project.id,
                "parent_id": module.id,
                "task_type": "development",
                "hours_cap": 0.5,
            })

    def test_levels_three_and_four_share_the_level_three_cap(self):
        """N3 and N4 charge hours; N4 uses what is left in its N3."""
        module, activity, first_child = self._create_branch("S", cap=4.0)
        second_child = self._create_task(
            "Ajuste del cliente",
            parent_id=activity.id,
            task_type="functional",
            stage_id=self.functional_stage.id,
        )
        with self.assertRaises(UserError), self.env.cr.savepoint():
            self._create_timesheet(module, 0.5)
        with self.assertRaises(UserError), self.env.cr.savepoint():
            self._create_timesheet(self.root, 0.5)

        self._create_timesheet(activity, 1.0)
        self.assertEqual(first_child.config_available_hours, 3.0)
        self._create_timesheet(first_child, 1.0)
        self._create_timesheet(second_child, 1.0)
        self.assertEqual(activity.config_available_hours, 1.0)
        self.assertEqual(second_child.config_available_hours, 1.0)
        with self.assertRaises(UserError), self.env.cr.savepoint():
            self._create_timesheet(second_child, 1.5)
        line = self._create_timesheet(second_child, 1.0)
        self.assertEqual(activity.config_available_hours, 0.0)

        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            self._create_task("Ajuste sin horas", parent_id=activity.id)
        with self.assertRaises(UserError), self.env.cr.savepoint():
            self._create_timesheet(activity, 0.5)
        with self.assertRaises(UserError), self.env.cr.savepoint():
            line.unit_amount = 1.5
        with self.assertRaises(UserError), self.env.cr.savepoint():
            activity.with_user(self.pm).hours_cap = 3.0

    def test_level_three_request_extends_the_whole_cascade(self):
        """An approved N3 request extends levels 3, 2 and 1 alike."""
        module, activity, child = self._create_branch("R", cap=2.0)
        child.user_ids = [(6, 0, self.worker.ids)]
        self.assertTrue(
            activity.with_user(self.worker).can_request_additional_hours
        )
        self.assertFalse(
            activity.with_user(self.approver).can_request_additional_hours
        )
        Request = self.env["project.task.hours.request"]
        with self.assertRaises(UserError), self.env.cr.savepoint():
            Request.with_user(self.worker).create({
                "task_id": activity.id,
                "requested_hours": 1.0,
                "reason": "Todavía quedan horas",
            })
        self._create_timesheet(child, 2.0)
        with self.assertRaises(AccessError), self.env.cr.savepoint():
            Request.with_user(self.approver).create({
                "task_id": activity.id,
                "requested_hours": 1.0,
                "reason": "Sin rol en el proyecto",
            })
        request = Request.with_user(self.worker).create({
            "task_id": activity.id,
            "requested_hours": 1.0,
            "reason": "El cliente pidió un ajuste",
        })
        self.assertEqual(request.task_id, activity)
        self.assertEqual(request.previous_hours_cap, 2.0)
        self.assertIn(request, activity.hours_request_ids)

        request.with_user(self.approver).action_approve()
        self.assertEqual(request.state, "approved")
        self.assertEqual(activity.hours_cap, 3.0)
        self.assertEqual(module.hours_cap, 3.0)
        self.assertEqual(self.root.hours_cap, 5.0)
        self._create_timesheet(child, 1.0)
        with self.assertRaises(UserError), self.env.cr.savepoint():
            self._create_timesheet(child, 0.5)

    def test_request_approval_on_branch_already_over_its_cap(self):
        """Legacy overconsumption does not block a smaller approved request."""
        _, activity, child = self._create_branch("L", cap=2.0)
        self._create_timesheet(child, 2.0)
        # Branches charged under the former shared allowance can exceed
        # their own cap.
        self.env.cr.execute(
            "UPDATE project_task SET hours_cap = 1.0 WHERE id = %s",
            [activity.id],
        )
        activity.invalidate_cache(["hours_cap"])
        request = self.env["project.task.hours.request"].with_user(
            self.pm
        ).create({
            "task_id": activity.id,
            "requested_hours": 0.5,
            "reason": "Regularizar una rama heredada",
        })
        request.with_user(self.approver).action_approve()
        self.assertEqual(activity.hours_cap, 1.5)
        with self.assertRaises(UserError), self.env.cr.savepoint():
            self._create_timesheet(child, 0.5)

    def test_finalization_counts_descendant_hours_for_levels_one_to_three(self):
        """A parent can finish when its descendant owns the timesheet hours."""
        _, _, child = self._create_branch("Finalization", cap=2.0)
        with self.assertRaises(UserError):
            self.root.stage_id = self.done_stage

        self._create_timesheet(child, 0.5)
        self.root.stage_id = self.done_stage
        self.assertEqual(self.root.stage_id, self.done_stage)
    def test_restricted_user_charges_level_four_without_seeing_ancestors(self):
        """Hidden ancestors must not block a restricted user's own N4 task."""
        restricted_group = self.env["res.groups"].create({
            "name": "Restricted task access (test)",
        })
        # Same global rule as project_restricted_task_access, keyed by group id.
        self.env["ir.rule"].create({
            "name": "Restricted tasks (test)",
            "model_id": self.env.ref("project.model_project_task").id,
            "domain_force": (
                "['|', ('user_ids', 'in', user.id), "
                "('create_uid', '=', user.id)] "
                "if %d in user.groups_id.ids else [(1, '=', 1)]"
            ) % restricted_group.id,
        })
        restricted = new_test_user(
            self.env,
            login="config_hierarchy_restricted",
            groups=(
                "project.group_project_user,"
                "hr_timesheet.group_hr_timesheet_user,hr.group_hr_user"
            ),
        )
        restricted.groups_id = [(4, restricted_group.id)]
        restricted_employee = self.env["hr.employee"].create({
            "name": "Restricted Configuration Worker",
            "user_id": restricted.id,
        })
        module, activity, functional = self._create_branch("R", cap=2.0)
        functional.user_ids = [(6, 0, restricted.ids)]
        self.env["project.task"].invalidate_cache()

        as_restricted = functional.with_user(restricted)
        self.assertEqual(as_restricted.config_available_hours, 2.0)
        line = self._create_timesheet(
            functional, 0.5, user=restricted, employee=restricted_employee,
        )
        self.assertEqual(line.task_id, functional)
        self.assertEqual(self.root._get_budget_consumed_hours(), 0.5)
        for hidden in (module, activity, self.root):
            with self.assertRaises(AccessError):
                hidden.with_user(restricted).read(["name"])

    def test_development_level_four_keeps_segment_caps_and_margin(self):
        """A Development N4 applies segment caps, Margin and hierarchy caps."""
        dev_stage = self.env["project.task.type"].create({
            "name": "Desarrollo",
            "timesheet_stage_type": "development",
            "task_type_scope": "development",
            "workflow_allow_technical_leader": True,
            "project_ids": [(6, 0, self.project.ids)],
        })
        module = self._create_task(
            "Módulo Dev", parent_id=self.root.id, hours_cap=3.0,
        )
        activity = self._create_task(
            "Actividad Dev", parent_id=module.id, hours_cap=3.0,
        )
        development = self._create_task(
            "Tarea Dev N4",
            parent_id=activity.id,
            task_type="development",
            stage_id=dev_stage.id,
            estimated_dev_hours=1.0,
            margin_hours=1.0,
        )
        self.assertEqual(development.config_level, 4)
        self.assertTrue(development.can_request_additional_hours)

        self._create_timesheet(development, 1.0)
        with self.assertRaises(UserError):
            self._create_timesheet(development, 0.5)

        request = self.env["project.task.hours.request"].create({
            "task_id": development.id,
            "segment": "development",
            "requested_hours": 0.5,
            "reason": "Margen de Desarrollo en la N4",
        })
        self.assertTrue(request.margin_authorization)
        request.with_user(self.approver).action_approve()
        self.assertEqual(self.root.hours_cap, 4.0)
        self._create_timesheet(development, 0.5)
        with self.assertRaises(UserError):
            self._create_timesheet(development, 0.5)
