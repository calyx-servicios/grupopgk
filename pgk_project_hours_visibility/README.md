# PGK Project Hours Visibility

Restringe por grupo de usuario qué campos de horas de la tarea (`project.task`) ve cada rol. La restricción está en el campo (`groups`), así que aplica también a exportaciones, reportes y llamadas a la API, no solo a la vista.

| Rol (grupo) | Ve |
|---|---|
| Developer | Horas Estimadas Dev |
| Deployer | Horas Estimada Deploy |
| Funcional | Horas Estimada Funcional Pruebas, Horas UAT/Soporte, UAT/Soporte consumidas y disponibles, Horas disponibles |
| PM / Líder Técnico / Scrum Master (todos) | Todos, incluidos Horas Margen y Tope de horas |
| Sin grupo de rol | Todos, incluidos Horas Margen y Tope de horas |

El Nivel de Configuración no se restringe. «Tope de horas actual» del asistente «Solicitar horas adicionales» toma el tope de la tarea y sigue la misma regla. Quién puede editar cada campo no cambia: sigue en `project_hours_request`.

## Configuración

Ajustes › Usuarios › usuario › sección «Horas de tareas por rol»: marcar un único rol. Un usuario que cumple más de un rol lleva solo «PM / Líder Técnico / Scrum Master (todos)»; el sistema rechaza dos roles a la vez, porque con dos no vería ninguno de los dos campos.
