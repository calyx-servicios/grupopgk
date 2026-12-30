# Timesheet Activity Management - Helpdesk

Agrega **Fecha de actividad** y **Tipo de hora** a la pestaña *Hojas de horas*
del ticket de Mesa de ayuda (`helpdesk_mgmt_timesheet`), en la lista y en el
formulario de cada línea.

Se muestran, y son obligatorios en las horas nuevas, si la compañía del empleado tiene activo el
check "Exigir tipo de hora y fecha de actividad" y el proyecto del ticket no
está marcado como "Proyecto RPA". Los aprobadores de horas
también los ven si alguna línea del ticket es de un empleado de esas compañías.

Sin este addon, el ticket no muestra los campos y los empleados de esas
compañías reciben al guardar el error "Toda carga de horas debe indicar un tipo
de hora.".

Igual que en la hoja SIGE, la descripción pasa a ser obligatoria cuando el tipo
de hora se incluye en el reporte de gestión.

Las horas ya cargadas se pueden editar sin completar los datos, y no impiden
cambiar el proyecto del ticket.

## Instalación

Instalar con `helpdesk_mgmt_timesheet` y `timesheet_activity_management` ya
instalados. El check se activa en la ficha de la compañía. Para que el temporizador del ticket
(Iniciar trabajo / Reanudar) también pida tipo y fecha, instalar
`timesheet_activity_management_timer`.
