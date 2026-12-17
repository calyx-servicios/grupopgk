# Timesheet Activity Management - Helpdesk

Agrega **Fecha de actividad** y **Tipo de hora** a la pestaña *Hojas de horas*
del ticket de Mesa de ayuda (`helpdesk_mgmt_timesheet`), en la lista y en el
formulario de cada línea.

`timesheet_activity_management` exige esos dos datos en toda carga de horas.
Sin este addon, el ticket no los muestra y al guardar aparece el error
"Toda carga de horas debe indicar un tipo de hora.".

Igual que en la hoja SIGE, la descripción pasa a ser obligatoria cuando el tipo
de hora se incluye en el reporte de gestión.

## Instalación

Instalar con `helpdesk_mgmt_timesheet` y `timesheet_activity_management` ya
instalados. No requiere configuración. Para que el temporizador del ticket
(Iniciar trabajo / Reanudar) también pida tipo y fecha, instalar
`timesheet_activity_management_timer`.
