import logging

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    """Give level-two tasks without a cap the sum of their level-three caps.

    Level-two caps are now mandatory and limit their children. Existing
    inconsistencies are only logged: they are fixed by the PM or through
    additional-hours requests.
    """
    cr.execute("""
        UPDATE project_task module
           SET hours_cap = children.total
          FROM (
                SELECT parent_id, SUM(COALESCE(hours_cap, 0)) AS total
                  FROM project_task
                 WHERE config_level = 3 AND active
                 GROUP BY parent_id
          ) children
         WHERE module.id = children.parent_id
           AND module.config_level = 2
           AND COALESCE(module.hours_cap, 0) = 0
     RETURNING module.id
    """)
    _logger.info(
        "Level-two caps set from their children: %s",
        [row[0] for row in cr.fetchall()],
    )
    cr.execute("""
        SELECT parent.id, parent.hours_cap, SUM(COALESCE(child.hours_cap, 0))
          FROM project_task parent
          JOIN project_task child
            ON child.parent_id = parent.id AND child.active
         WHERE parent.config_level IN (1, 2)
         GROUP BY parent.id, parent.hours_cap
        HAVING SUM(COALESCE(child.hours_cap, 0)) > COALESCE(parent.hours_cap, 0)
    """)
    for task_id, cap, allocated in cr.fetchall():
        _logger.warning(
            "Task %s: children caps (%s) exceed its cap (%s).",
            task_id, allocated, cap,
        )
