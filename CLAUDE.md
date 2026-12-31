# Grupo PGK

## Proyecto

- Odoo 15.0 Community. Verificá módulos, modelos y APIs contra el fuente de esa versión y edición. El submódulo `submodules/calyx-servicios/enterprise` trae cinco addons Enterprise: no están instalados en producción. No agregues dependencias hacia ellos sin confirmarlo.
- Ficha de `grupopgk` en `catalogo/proyectos.yaml` de `calyx-servicios/calyx-odoo-conocimiento`. Consultá ahí las listas de tareas, Drive y las referencias de acceso por ambiente. Si la versión o edición difiere de lo indicado en la rama, avisá.
- Leé `docs/arquitectura.md` antes de analizar cambios. Para actualizar la arquitectura usá `/calyx-odoo:docs arquitectura`.
- En una tarea, relevá las capacidades estándar y las restricciones reales antes de elegir solución y circuito. Configurar una capacidad existente no obliga a desarrollar un addon. OpenSpec corresponde a cambios de comportamiento propio o de una spec vigente; el objetivo de un piloto no condiciona esa elección. Usá las reglas publicadas de `/calyx-odoo:tarea`.
- En cualquier circuito, incluí en el alcance las fuentes compartidas del proyecto que hay que mantener. Documentá resultados, configuración y módulos efectivos por ambiente con fecha y evidencia; justificá el no cambio de specs o documentos cuando corresponda. El catálogo central se sincroniza por un circuito separado: no requiere un PR rutinario por tarea ni esperar su refresco para cerrar. Las lecciones corporativas conservan su aprobación separada.
- Todo trabajo conserva resultado, decisiones, alternativas relevantes, evidencia y pendientes en la tarea o documentación compartida de la organización, aunque no se implemente o no haya una lección adicional. Al tomar tareas o diseñar, usá la ficha y los índices para abrir esos originales pertinentes y comprobar su vigencia antes de decidir. Si el índice falta o está viejo, buscá en originales confirmados y habilitados de GitHub/ref, ClickUp o Drive y registrá la limitación. Respetá las pausas y retiros del registro compartido también en enlaces, derivados y cachés; el fallback no reactiva fuentes ni reemplaza su revisión explícita.

## Ramas y despliegue

- `15.0` es producción, `15.0_staging` es staging y `15.0_test` es test. Las tareas usan una rama por ambiente: `CU-<n>-TEST`, `CU-<n>-STG` y `CU-<n>-PROD` (también hay ramas `-MAIN` hacia producción).
- No hay despliegue automático: un push o un merge no actualiza los ambientes ni reinicia Odoo. Los workflows de `.github/workflows/` no se usan. Indicá en la tarea los pasos de despliegue, submódulos y módulos que hagan falta.
- Staging y test tienen los mismos addons propios. Producción difiere en los desarrollos sin subir, y los submódulos difieren entre las tres ramas. Compará contra la rama de destino antes de promover un cambio. `docs/arquitectura.md` describe la rama en la que está: no lo copies de una a otra.

## Entorno local

- El README describe la puesta en marcha común del repo. Las rutas y los comandos propios de cada máquina pueden ir en `CLAUDE.local.md`, fuera de Git.
