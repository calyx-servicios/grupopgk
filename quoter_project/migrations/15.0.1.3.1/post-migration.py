# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl-3.0.html)


def migrate(cr, version):
    """Las Tareas Padre generadas sin descripción no se podían guardar desde la
    pantalla (la descripción es obligatoria en el formulario): se les carga el
    servicio vendido y sus horas."""
    if not version:
        return
    cr.execute(
        """
        UPDATE project_task t
           SET description = '<p>Servicio vendido en la cotización '
                || COALESCE(o.name, '') || ': '
                || floor(t.quoter_sold_hours)::int || ':'
                || lpad(round((t.quoter_sold_hours - floor(t.quoter_sold_hours)) * 60)::int::text, 2, '0')
                || ' h.</p>'
          FROM sale_order_line l
          JOIN sale_order o ON o.id = l.order_id
         WHERE l.id = t.sale_line_id
           AND t.quoter_is_service_parent
           AND (t.description IS NULL
                OR regexp_replace(t.description, '<[^>]*>|\\s|&nbsp;', '', 'g') = '')
        """
    )
