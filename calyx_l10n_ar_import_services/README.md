# AR - TXT Libro IVA Digital Importaciones de Servicios

Genera desde el **Libro IVA Compras** (`account.vat.ledger`) el TXT de crédito fiscal por
importación de servicios del Libro IVA Digital. El archivo es
`LIBRO_IVA_DIGITAL_IMPORTACION_SERVICIOS_CREDITO_FISCAL` y tiene registros de 211 posiciones.

## Qué comprobantes se informan

Se informan las facturas de proveedor que cumplen todo lo siguiente:
- El proveedor tiene responsabilidad AFIP **9 – Cliente / Proveedor del Exterior**.
- El tipo de documento no tiene código AFIP: `FACTURAS Y COMPROBANTES DEL EXTERIOR` (FA-I).

Estos comprobantes no salen en los TXT habituales de compras (comprobantes y alícuotas), así que esos archivos no cambian.

Las notas de crédito del exterior (NC-I) no se informan, porque el diseño no admite importes negativos:
- Si las notas de crédito publicadas revierten por completo una factura, no se informa ninguna de las dos.
- Si la revierten en parte, la factura se informa por el neto y queda un aviso en el chatter del ledger.

## Uso

1. En la factura del exterior, completar la pestaña **Importación de servicios**:
   - Tipo de comprobante (Factura, Contrato u Otros). Si es "Otros", también la descripción.
   - Alícuota (21 % por defecto).
   - Fecha de ingreso del IVA.
   - Impuesto ingresado. El impuesto computable toma ese valor por defecto.
   - ID del pago: VEP, liquidación de la tarjeta o constancia.
   - CUIT de la entidad de pago.
2. En el ledger de compras, pestaña **Archivos TXT**, presionar **Generar TXT Importación de Servicios**.
   Si falta algún dato, se muestra un error con la lista de comprobantes y los datos que les faltan.

## Datos del prestador

- **CUIT del prestador:** si el proveedor está identificado con CUIT, se informa ese CUIT. Si no, el CUIT genérico de su país: el de persona jurídica o el de persona física, según *Es una empresa*. El proveedor tiene que tener país cargado.
- **NIF del prestador:** la identificación fiscal del proveedor (campo NIF/VAT), cuando no es un CUIT.
