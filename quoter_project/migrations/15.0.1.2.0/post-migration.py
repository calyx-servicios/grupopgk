# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl-3.0.html)


def migrate(cr, version):
    """Las tareas de servicio ya generadas por el alta del proyecto pasan a ser
    Tareas Padre: sus horas planificadas (las de la venta) quedan como horas vendidas."""
    if not version:
        return
    cr.execute(
        """
        UPDATE project_task t
           SET quoter_is_service_parent = TRUE,
               quoter_sold_hours = COALESCE(t.planned_hours, 0)
          FROM project_project p
         WHERE t.project_id = p.id
           AND p.quoter_area_block_id IS NOT NULL
           AND t.parent_id IS NULL
           AND t.sale_line_id IS NOT NULL
        """
    )
