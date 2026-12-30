Horas de gestión y reuniones internas
======================================

El módulo ``timesheet_activity_management`` agrega un catálogo administrable,
fecha de actividad, dashboard de consulta y reporte semanal de horas. Instalar
junto con ``timesheet_activity_management_reclassify`` para conservar tipo y
fecha en la reclasificación SIGE. Si está activo el temporizador OCA, instalar
``timesheet_activity_management_timer``. Para la carga desde los tickets,
instalar ``timesheet_activity_management_helpdesk``.

Configuración inicial
---------------------

0. En **Ajustes → Compañías**, activar ``Exigir tipo de hora y fecha de
   actividad`` en las compañías que clasifican sus horas. Viene desactivado:
   hasta activarlo, nadie está obligado a clasificar. Después, en
   **Proyecto → Configuración → Proyectos Odoo / RPA**, marcar los proyectos
   RPA. La lista permite marcar varios a la vez; los checks también están en la
   ficha del proyecto y son excluyentes.
1. Asignar ``Administración de horas de gestión`` a quienes administrarán
   tipos y configuración. Este grupo también habilita la consulta.
2. Asignar ``Consulta de horas de gestión`` al Director de Operaciones y a
   las personas autorizadas a consultar el detalle. Los datos se restringen
   a sus compañías permitidas.
3. Revisar los tipos iniciales Gestión y Reunión interna, incluidos en el
   reporte, y Soporte, excluido. El administrador puede ajustar esta propiedad
   y crear otros tipos. Archivar tipos en vez de borrarlos si ya están usados.
4. Crear la configuración de cada compañía, indicar el correo del Director de
   Operaciones y activar el envío semanal una vez validado el ambiente.
5. Enviar un reporte de prueba antes de dar por habilitado el correo. El cron
   diario evalúa el horario local y encola el reporte los lunes a las 08:00 de
   ``America/Argentina/Buenos_Aires``. No envía si la compañía no está
   configurada y activada.

Carga y clasificación
---------------------

Toda carga **nueva** con proyecto y horas debe informar Tipo de hora y Fecha de
actividad si se cumplen las dos condiciones:

* la compañía del **empleado** tiene activo el check (no importa la compañía del
  proyecto);
* el proyecto **no** está marcado como ``Proyecto RPA``. Un proyecto marcado como
  ``Proyecto Odoo`` y uno sin marcar los exigen por igual.

En los demás casos los campos no se muestran ni se exigen, y las líneas que ya
los tenían conservan sus datos. Decide el proyecto, no el equipo de quien carga.

El parte SIGE y el temporizador muestran los campos al elegir un proyecto que los
exige. En una tarea o un ticket con horas de varias personas, los aprobadores de
horas ven las columnas si alguna línea las exige; el resto, según su compañía y
el proyecto. La lista general de horas las muestra según la compañía activa.

La fecha SIGE conserva su comportamiento existente y no
reemplaza a la fecha real de actividad. Para Gestión y Reunión interna, la
descripción debe explicar la actividad; no se aceptan textos vacíos ni ``/``.
Soporte y otros tipos excluidos no exigen una justificación específica.

La clasificación se exige al crear la carga, en servidor además de las vistas,
incluyendo importaciones y RPC. Las horas ya cargadas se pueden editar, o mover
de proyecto desde la línea, la tarea o el ticket, sin completarla. Las líneas
contables, de consolidación y auxiliares de SIGE quedan excluidas. Las tareas,
etapas, límites de horas y controles UAT existentes permanecen activos.

Las líneas históricas no reciben tipo ni fecha inventados. El dashboard incluye
una acción ``Pendientes de completar`` para encontrar datos incompletos de los
empleados de compañías con el check activo, salvo en proyectos RPA. No se
incluyen en una semana hasta contar con su clasificación y fecha de actividad.
Al editar una carga histórica los campos se pueden completar, pero no son
obligatorios.

Dashboard y envíos
------------------

El dashboard usa lista, tabla dinámica y gráfico estándar de Odoo. Sus
dimensiones incluyen cliente del proyecto, proyecto/tema, Tipo de hora, PM,
líder técnica y empleado. El filtro Funcionales consulta a los funcionales
actualmente asignados al proyecto: elegir cualquiera de ellos no duplica las
horas. Los responsables y el cliente se presentan según la configuración
actual del proyecto, también para las líneas anteriores.

El correo contiene el total semanal y adjunta un Excel con detalle, horas y
justificación. Los períodos son lunes a domingo anteriores, calculados en la
zona horaria de Argentina, e incluyen cargas guardadas aunque SIGE siga abierto.
Las correcciones posteriores actualizan el dashboard; se puede regenerar y
reenviar una semana desde el menú de administración. Los reenvíos quedan
registrados y no generan rectificaciones automáticas.

El correo se encola en ``mail.mail``; que esté en cola no confirma entrega SMTP.
Los errores de generación quedan registrados en ``Envíos semanales`` y en el
log de Odoo. Los tipos incluidos y los correos se deben probar en una base no
productiva antes de activar el cron.
