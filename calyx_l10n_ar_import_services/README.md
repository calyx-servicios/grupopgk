# AR - Comprobantes del exterior en el TXT de compras

Agrega al TXT de comprobantes de compras del Libro IVA Digital (`REGINFO_CV_CBTE`, botón
**Compute TXT Data** del Libro IVA Compras) las compras a proveedores del exterior que hoy
quedan afuera porque su tipo de documento no tiene código AFIP.

## Qué comprobantes se agregan

Comprobantes de proveedor publicados que cumplen todo lo siguiente:
- El proveedor tiene responsabilidad AFIP **9 – Cliente / Proveedor del Exterior**.
- El tipo de documento no tiene código AFIP: `FACTURAS Y COMPROBANTES DEL EXTERIOR` (FA-I) o
  `NOTAS DE CREDITO Y REEMBOLSOS DEL EXTERIOR` (NC-I).

Los comprobantes del exterior que ya tienen código (por ejemplo OC-X, código 99) siguen
saliendo como hasta ahora.

## Cómo se informan

Como comprobantes que no discriminan IVA (tipo C), según el diseño de ARCA:

| Campo | Valor |
|---|---|
| Tipo de comprobante | `041` (Otros comprobantes C RG 1415) para FA-I, `038` (Notas de crédito RG 1415) para NC-I |
| Punto de venta | `00001` |
| Número | Solo los dígitos del número del proveedor (`IN-003-740-724` → `3740724`). Sin dígitos: ID interno |
| Documento del vendedor | `80` + CUIT del proveedor si está identificado con CUIT; si no, CUIT país (jurídica o física según *Es una empresa*) |
| Importe total | Total del comprobante, en moneda original si es en moneda extranjera (mismo criterio que `l10n_ar_reports_purchase_fx`) |
| No gravado / exento | 0 (el comprobante C no los discrimina) |
| Cantidad de alícuotas | `0`: no se generan registros en el TXT de alícuotas |
| Código de operación | `A` (No alcanzado) |
| Crédito fiscal computable | 0 |

Los registros se agregan al final del TXT de comprobantes; las líneas de los demás
comprobantes y los TXT de alícuotas e importaciones no cambian.

## Validaciones

- Si a un comprobante le falta el CUIT del vendedor (proveedor sin país ni CUIT) o el código
  AFIP de la moneda, no se generan los TXT y se muestra la lista de comprobantes con lo que falta.
- Si dos comprobantes del exterior quedan con el mismo tipo, número y CUIT, se avisa en el
  chatter del Libro IVA: el aplicativo de ARCA los tomaría como el mismo comprobante.
