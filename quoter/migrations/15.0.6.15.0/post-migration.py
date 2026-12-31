# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl-3.0.html)
"""Propuestas que ya estaban en Enviada al Cliente: fecha de envío aproximada.

No hay registro previo de cuándo se enviaron; se usa la última modificación, que en
ese estado bloqueado coincide con el cambio de estado.
"""


def migrate(cr, version):
    cr.execute(
        """
        UPDATE sale_order
           SET quoter_sent_to_client_date = write_date,
               quoter_sent_to_client_user_id = write_uid
         WHERE quoter_workflow_state = 'enviado_cliente'
           AND quoter_sent_to_client_date IS NULL
        """
    )
