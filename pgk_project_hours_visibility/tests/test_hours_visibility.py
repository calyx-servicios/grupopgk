from lxml import etree

from odoo.exceptions import AccessError, ValidationError
from odoo.tests import TransactionCase, tagged
from odoo.tests.common import new_test_user

_M = "pgk_project_hours_visibility."
DEV_FIELDS = {"estimated_dev_hours"}
DEPLOY_FIELDS = {"estimated_deploy_hours"}
FUNCTIONAL_FIELDS = {
    "estimated_functional_test_hours",
    "estimated_uat_support_hours",
    "uat_consumed_hours",
    "uat_remaining_hours",
    "config_available_hours",
}
ALL_FIELDS = (
    DEV_FIELDS | DEPLOY_FIELDS | FUNCTIONAL_FIELDS
    | {"margin_hours", "hours_cap"}
)
VISIBLE_BY_ROLE = {
    "developer": DEV_FIELDS,
    "deployer": DEPLOY_FIELDS,
    "functional": FUNCTIONAL_FIELDS,
    "all": ALL_FIELDS,
    "none": ALL_FIELDS,
}
BASE_GROUPS = (
    "project.group_project_user,hr_timesheet.group_hr_timesheet_user,"
    "base.group_allow_export"
)


@tagged("post_install", "-at_install")
class TestHoursVisibility(TransactionCase):
    """Each role sees only its task hours fields and can still move cards."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.users = {}
        for role in VISIBLE_BY_ROLE:
            groups = BASE_GROUPS
            if role != "none":
                groups += f",{_M}group_role_{role}"
            cls.users[role] = new_test_user(
                cls.env, login=f"hours_visibility_{role}", groups=groups,
            )
        cls.project = cls.env["project.project"].create({
            "name": "Hours visibility",
            "privacy_visibility": "employees",
            "user_id": cls.users["all"].id,
            "technical_leader_id": cls.users["all"].id,
            "workflow_developer_ids": [(6, 0, cls.users["developer"].ids)],
            "workflow_deployer_ids": [(6, 0, cls.users["deployer"].ids)],
            "workflow_functional_ids": [(6, 0, cls.users["functional"].ids)],
            "workflow_scrum_master_ids": [(6, 0, cls.users["none"].ids)],
        })
        stage_vals = {
            "task_type_scope": "development",
            "workflow_allow_pm": True,
            "workflow_allow_technical_leader": True,
            "workflow_allow_scrum_master": True,
            "workflow_allow_functional": True,
            "workflow_allow_developer": True,
            "workflow_allow_deployer": True,
            "project_ids": [(6, 0, cls.project.ids)],
        }
        cls.origin = cls.env["project.task.type"].create(
            dict(stage_vals, name="Visibility origin"),
        )
        cls.destination = cls.env["project.task.type"].create(
            dict(stage_vals, name="Visibility destination"),
        )
        cls.task = cls._create_task()

    @classmethod
    def _create_task(cls):
        return cls.env["project.task"].with_context(
            tracking_disable=True,
        ).create({
            "name": "Visibility card",
            "description": "Hours visibility test context.",
            "project_id": cls.project.id,
            "task_type": "development",
            "stage_id": cls.origin.id,
            "user_ids": [(6, 0, [u.id for u in cls.users.values()])],
            "estimated_dev_hours": 3.0,
            "estimated_deploy_hours": 2.0,
            "estimated_functional_test_hours": 1.0,
            "margin_hours": 1.0,
            "hours_cap": 8.0,
        })

    def test_fields_get_and_export_follow_role(self):
        """Hidden fields are not offered for export or reporting."""
        Task = self.env["project.task"]
        for role, visible in VISIBLE_BY_ROLE.items():
            with self.subTest(role=role):
                offered = set(
                    Task.with_user(self.users[role]).fields_get()
                ) & ALL_FIELDS
                self.assertEqual(offered, visible)

    def test_read_follows_role(self):
        """Reading another role's field through the API is refused."""
        for role, visible in VISIBLE_BY_ROLE.items():
            task = self.task.with_user(self.users[role])
            for field_name in ALL_FIELDS:
                with self.subTest(role=role, field=field_name):
                    if field_name in visible:
                        task.read([field_name])
                    else:
                        with self.assertRaises(AccessError):
                            task.read([field_name])

    def test_form_view_follows_role(self):
        """The task form drops the fields of other roles."""
        for role, visible in VISIBLE_BY_ROLE.items():
            with self.subTest(role=role):
                arch = self.env["project.task"].with_user(
                    self.users[role],
                ).fields_view_get(view_type="form")["arch"]
                names = set(
                    etree.fromstring(arch).xpath("//field/@name")
                ) & ALL_FIELDS
                self.assertEqual(names, visible)

    def test_configuration_level_visible_to_every_role(self):
        for role, user in self.users.items():
            with self.subTest(role=role):
                self.assertIn(
                    "config_level",
                    self.env["project.task"].with_user(user).fields_get(),
                )

    def test_every_role_moves_the_card(self):
        """Changing the stage and reloading the card works for every role."""
        for role, user in self.users.items():
            with self.subTest(role=role):
                task = self._create_task().with_user(user)
                task.write({"stage_id": self.destination.id})
                self.assertEqual(task.stage_id, self.destination)
                for view_type in ("form", "kanban"):
                    fields = task.fields_view_get(view_type=view_type)[
                        "fields"
                    ]
                    task.read(list(fields))

    def test_single_role_per_user(self):
        """Two roles would hide both fields: only one role is allowed."""
        deployer = self.env.ref(_M + "group_role_deployer")
        with self.assertRaises(ValidationError):
            self.users["developer"].groups_id = [(4, deployer.id)]
        with self.assertRaises(ValidationError):
            deployer.users = [(4, self.users["functional"].id)]

    def test_export_follows_role(self):
        """Hidden fields cannot be exported by naming them in the request."""
        task = self.task.with_user(self.users["developer"])
        self.assertEqual(
            task.export_data(["name", "estimated_dev_hours"])["datas"][0][1],
            3.0,
        )
        for path in ("estimated_deploy_hours", "margin_hours"):
            with self.subTest(path=path), self.assertRaises(AccessError):
                task.export_data(["name", path])

    def test_read_group_follows_role(self):
        """Pivot and graph views cannot aggregate hidden fields."""
        Task = self.env["project.task"].with_user(self.users["deployer"])
        domain = [("id", "=", self.task.id)]
        result = Task.read_group(
            domain, ["estimated_deploy_hours:sum"], ["project_id"],
        )
        self.assertEqual(result[0]["estimated_deploy_hours"], 2.0)
        for spec in (
            "estimated_dev_hours:sum",
            "dev:sum(estimated_dev_hours)",
            "margin_hours",
        ):
            with self.subTest(spec=spec), self.assertRaises(AccessError):
                Task.read_group(domain, [spec], ["project_id"])
        with self.assertRaises(AccessError):
            Task.read_group(domain, ["name"], ["margin_hours"])

    def test_server_rules_read_hidden_fields(self):
        """Controls that depend on hidden fields still compute for a role."""
        task = self.task.with_user(self.users["developer"])
        task.invalidate_cache()
        task.read(["can_request_additional_hours"])
        self.assertEqual(task._get_planned_hours("deploy"), 2.0)
        self.assertEqual(task.hours_cap, 8.0)

    def test_hours_request_wizard_follows_role(self):
        """The wizard opens for every role; its related cap follows the task.

        A related field inherits the groups of its target, so the current cap
        shown in the wizard is hidden from the same roles as the task cap.
        """
        Wizard = self.env["project.task.hours.request.wizard"]
        for role, visible in VISIBLE_BY_ROLE.items():
            with self.subTest(role=role):
                wizard = Wizard.with_user(self.users[role]).create({
                    "task_id": self.task.id,
                    "requested_hours": 1.0,
                    "reason": "Visibility check",
                })
                arch = wizard.fields_view_get(view_type="form")["arch"]
                in_view = "current_hours_cap" in etree.fromstring(
                    arch,
                ).xpath("//field/@name")
                self.assertEqual(in_view, "hours_cap" in visible)
                if "hours_cap" in visible:
                    self.assertEqual(wizard.current_hours_cap, 8.0)
