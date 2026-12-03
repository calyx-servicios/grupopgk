def migrate(cr, version):
    """Derive the legacy Development flag from the task type."""
    cr.execute("""
        UPDATE project_task
           SET development_card = COALESCE(task_type = 'development', FALSE)
    """)
