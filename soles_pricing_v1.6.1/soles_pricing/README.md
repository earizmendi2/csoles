# Control de Precios · Soles (Odoo 18) — v1.6.1

Dos módulos:

| Módulo | Qué hace | Depende de |
|---|---|---|
| `soles_pricing` | Motor de precios, niveles, excepciones, cotización, aprobaciones, métricas y API | `sale_management`, `mail` |
| `soles_pricing_website` | Lleva el motor al eCommerce (descuento web, precios ocultos, solo partners aprobados) | `soles_pricing`, `website_sale` (se instala solo si existe eCommerce) |
| `soles_pricing_hr` | Permite que la matriz use al jefe del vendedor (campo *Gerente* de Empleados) | `soles_pricing`, `hr` (se instala solo si existe Empleados) |

---

## 1. Cómo decide el precio

Para cada **cliente + SKU**:

1. **Excepción del cliente** activa que cubra el SKU → gana siempre sobre el nivel.
   * Descuento % sobre SKU(s), marca, tipo de producto o categoría (incluye subcategorías).
   * Precio fijo en USD **solo por SKU** (una excepción por SKU).
   * Si dos excepciones cubren el mismo SKU gana la **asignada más recientemente**.
2. **Nivel del cliente en la categoría del producto** (ej. Gold en Módulos, Silver en Inversores).
   Si hay nivel en la categoría y en la subcategoría, gana la subcategoría. Si no hay, usa el **nivel por defecto**.
3. **Regla más particular del nivel**. El SKU siempre gana; entre **Marca**, **Tipo de producto** y **Categoría** el orden se configura en *Control de Precios › Configuración › Ajustes* (por defecto Marca 30 › Tipo 20 › Categoría 10). Entre categorías gana la subcategoría más profunda.
   Cada regla tiene: desc. **mínimo**, **sugerido**, **máximo** (tope del vendedor) y **eCommerce**.

Todo se calcula en **USD** (parámetro `soles_pricing.currency`) y se convierte a la moneda de la cotización con el tipo de cambio de Odoo (DOF) si fuera distinta.

## 2. Conflictos entre excepciones

* Al pulsar **Activar** en una excepción, si cubre SKUs que ya tienen otra excepción activa del cliente, se abre un **modal** para elegir cuál gana en cada caso.
  * Gana la nueva → la anterior se **archiva** (estado *Reemplazada*) o se le excluyen esos SKUs.
  * Gana la existente → la nueva excluye esos SKUs.
* Nada se borra: queda el historial en el chatter.
* **Desde la ficha del cliente** (pestaña *Niveles de precio*) se ven las excepciones activas y en borrador, se crean, se editan (clic en la fila), se **activan** y se **cancelan**. En una excepción activa se puede cambiar el descuento / precio pactado, la vigencia y las notas (cuenta como nueva asignación); para cambiar a qué productos aplica, se cancela y se crea otra.
* Si por alguna razón quedan dos excepciones superpuestas (importaciones), el motor aplica la **más reciente**.

## 3. Cotización

Columnas nuevas en las líneas: **Precio lista**, **Origen** (nivel/regla o excepción), **Rango** y **Desc. real %** (equivalente sobre lista).

* La línea se llena con el precio de lista (o el precio fijo) y el **descuento sugerido**.
* **Precio unitario bloqueado** (Ajustes › *Bloquear el precio unitario en cotizaciones*): el vendedor solo mueve el % de descuento; el precio no se puede cambiar ni en pantalla ni por API / importación (en altas y duplicados se corrige solo al precio oficial; en modificaciones se rechaza).
* **Pueden cambiar el precio** (Ajustes, o el permiso *Control de Precios: modificar precio unitario* en el usuario): cambian precio y descuento libremente **sin aprobación**; la línea queda marcada *Autorizado por permiso de …* y así aparece en el concentrado.
* El vendedor puede cambiar el descuento o el precio. Si el **descuento real** supera el tope:
  * la línea se marca en rojo y la cotización queda bloqueada con el aviso *Descuento fuera de rango*;
  * el vendedor presiona **Solicitar aprobación** (o intenta Enviar / Confirmar) y aparece una **confirmación** con las líneas que exceden, cuántos puntos y a quién se enviará; puede escribir una **justificación** y **Enviar a aprobación** o cancelar y ajustar;
  * al enviar, la cotización queda **Pendiente de aprobación** y se notifica a los aprobadores (actividad + mensaje, con la justificación);
  * puede guardarse y editarse, pero **no** se puede enviar, imprimir, previsualizar en portal, confirmar ni facturar. Si cambia los descuentos mientras está pendiente, la solicitud se cancela y debe volver a confirmar.
* **Nadie aprueba su propio descuento**: el vendedor de la cotización y quien envía la solicitud se excluyen de los aprobadores, aunque sean Administradores de precios o estén en la matriz. Si no queda ningún aprobador, el sistema pide configurar la matriz.
* Aviso en la cotización: *"La línea pide 10.00% con tope de 3.00% (+7.00 puntos)"* (o *"3 líneas exceden su tope; la mayor…"*).
* Al aprobarse o rechazarse se avisa **al vendedor de la cotización y a quien envió la solicitud** con un **mensaje directo en Conversaciones** de parte de quien decidió (aparece en Odoo aunque el usuario reciba notificaciones por correo), con número de cotización, cliente y detalle de lo aprobado / motivo del rechazo. No se crea actividad en el reloj del vendedor.
* El aviso de la cotización muestra el resultado: *"Descuento rechazado. Rechazado por Líder · margen insuficiente"*. Si se intenta enviar / imprimir / confirmar, el mensaje dice el estado real: pendiente (con quién y desde cuándo), rechazado (por quién, cuándo y motivo) o sin enviar.
* El aprobador tiene **un solo botón, "Aprobar / rechazar descuento"**; en la ventana elige la decisión (el motivo es obligatorio al rechazar).
* **Administradores de precios**: cambian precio y descuento libremente sin aprobación (siempre incluidos en *Pueden cambiar el precio*).
* Los vendedores tienen **Ventas › Pedidos › Mis solicitudes de descuento** (todas, no solo pendientes) y el filtro *Mis solicitudes de descuento* en cotizaciones.
* Al aprobarse se libera. Si se rechaza se avisa con el motivo; al cambiar los descuentos se genera una nueva solicitud.
* Si después de aprobada se sube el descuento por encima de lo aprobado, se pide aprobación otra vez.
* "Actualizar precios" **no** borra los descuentos capturados por el vendedor. Botón **Descuentos sugeridos** para regresar todo al sugerido.
* Al confirmar la venta se **congela la foto** (nivel, regla, rango, descuento) para las métricas.

## 4. Matriz de aprobación (Control de Precios › Configuración › Matriz de aprobación)

Cada registro es un **paso**. Los pasos que apliquen (por equipo de ventas / vendedor y por **puntos fuera de rango**) se ejecutan **en orden**; el siguiente inicia cuando el anterior aprueba.

**¿Quién aprueba?** (por paso)

| Tipo | Se resuelve como |
|---|---|
| Persona(s) específica(s) | Las elegidas (uno o todos deben aprobar) |
| Grupo de permisos | Cualquier usuario del grupo |
| Jefe del vendedor (Empleados) | Campo *Gerente* de su ficha de empleado, **N niveles arriba** (requiere `soles_pricing_hr`) |
| Líder del equipo de ventas | Responsable del equipo de la cotización |
| Equipo de aprobación | Se reparte entre sus integrantes (ver abajo) |

**Si no hay a quién enviar** (sin jefe registrado, el jefe es el mismo vendedor, nadie disponible): *saltar el paso*, *enviar a aprobadores de respaldo* o *detener el envío y avisar*.

Reglas generales: el vendedor y quien envía nunca aprueban; si una persona ya aprobó en un paso anterior, ese paso se omite (aprueba una sola vez). Sin matriz configurada aprueba el grupo *Ventas / Administrador*.

**Tiempo límite (opcional por paso):** horas (0 = sin límite) y qué hacer al vencer: *recordatorio*, *reasignar dentro del equipo* o *subir al siguiente paso*. Lo revisa una tarea programada cada 15 minutos.

### Equipos de aprobación (Configuración › Equipos de aprobación)

* Integrantes, líder y modo de reparto: **Balanceado por carga** (por defecto: a quien tenga menos pendientes), **Por turnos** o **Todos pueden aprobar**.
* Interruptor **Disponible para aprobar** por integrante (vacaciones / ausencias): el reparto lo salta. Lo cambia la persona, el líder o un administrador.
* **Reasignar**: el líder del equipo o un administrador pasa una solicitud a otro integrante (queda registrado).

### Tiempos de aprobación

Se miden siempre, en **horas de calendario y horas laborales** (horario de la compañía u otro elegido en Ajustes; respeta días festivos del horario):
* por **solicitud** (envío → decisión, resultado, ronda);
* por **paso / aprobador** (asignación → decisión, reasignaciones, si venció);
* **ciclo de la cotización** (primera solicitud → liberada, incluyendo rechazos y reenvíos).

*Ajustes › Medir tiempos en* define la base de los tiempos límite y la medida que muestran por defecto los reportes **Tiempos de aprobación por solicitud** y **por aprobador** (Control de Precios › Reportes).

## 5. Concentrado por vendedor (Control de Precios › Reportes)

Pivote, gráfica y lista filtrables y agrupables por vendedor, equipo, cliente, SKU, categoría, marca, tipo de producto, nivel, origen del precio, quién aprobó y mes: importe a lista, importe descontado, **desc. promedio**, **desc. ponderado** (descontado / lista), **uso del rango** y líneas fuera de rango / aprobadas.

## 6. eCommerce (`soles_pricing_website`)

* Visitantes sin sesión: sin precios ni carrito (*Ajustes › Sitio web › Precios Soles: ocultar a visitantes*).
* Solo partners con **Partner aprobado** ven precios (*Precios Soles: solo partners aprobados*).
* El partner ve su precio con el **descuento eCommerce** de la regla (o su excepción) y el precio de lista tachado.
* Los pedidos web no pasan por aprobación.
* Preparado para MXN: crear otra lista con *Precios dinámicos Soles* en MXN y asignarla al sitio.

## 7. Seguridad (Ajustes › Usuarios › Control de Precios)

Selector con tres niveles; el menú **Ventas › Control de Precios** solo aparece a quien tenga alguno:
* **Consulta**: ve niveles, reglas, excepciones y el concentrado.
* **Aprobador de descuentos**: lo anterior + aprueba / rechaza (ve todas las cotizaciones).
* **Administrador de precios**: lo anterior + configura niveles, reglas, catálogos, excepciones, matriz, ajustes y migración.
* Los vendedores sin permiso no ven el menú, pero sí las columnas de precio/rango en sus cotizaciones.
* El módulo activa *Descuentos en líneas de venta* y *Listas de precios* para todos los usuarios internos (si "Listas de precios" se apagara, Odoo archivaría la lista de Soles al guardar Ajustes).
* Cada cliente tiene **"Aplicar nivel en eCommerce"**: si está apagado, en la tienda ve precio de lista (sus excepciones aplican según su propia opción).

## 8. Puesta en marcha

1. Instalar en **staging** (copiar ambas carpetas al repositorio de Odoo.sh). **Al instalar, todos los contactos quedan con la lista "Soles (USD) · Control de Precios"** y es la predeterminada para contactos nuevos (botón para repetirlo en Ajustes).
2. **Migrar campos de Studio** (*Configuración › Migrar datos de campos existentes*): destino *Marca* ← `x_studio_marca`, destino *Tipo de producto* ← `x_studio_many2one_field_9no_1k2oe7g64` (se proponen solos). Acepta campos de texto, selección o relación; crea los valores que falten y une mayúsculas/espacios ("growatt", "Growatt ", "GROWATT" = una marca). También puede llenar la **Categoría nativa** desde otro campo. Corre **en segundo plano por lotes** (≈ 20 000 productos en menos de 1 minuto), **no escribe en el chatter de los productos** y avisa al terminar; el avance y el resultado quedan en *Configuración › Historial de migraciones* (con botón Reintentar si falla). A partir de ahí el módulo usa sus propios campos.
3. **Nivel inicial** (*Configuración › Asignar nivel inicial*, o Ajustes › Nivel inicial de clientes): elige un nivel de los creados y aplícalo de una vez a **empresas, contactos o ambos**, solo a quien no tiene nivel o a todos; opción de que el nivel **aplique también en eCommerce** y de **marcarlos como partner aprobado** para la tienda. Corre en segundo plano (≈ 39 000 contactos en 2 min), sin escribir en el chatter; historial en *Configuración › Historial de asignaciones de nivel*. En Ajustes también se define el **nivel para clientes nuevos** (manual, eCommerce, importación o API).
4. Capturar **Precio de lista USD** en los productos (si queda en 0 se usa el precio de venta convertido).
5. Crear niveles y reglas. Asignar niveles por categoría y nivel por defecto a los clientes (pestaña *Niveles de precio*). Al asignar, el cliente recibe la lista **Soles · Precios por nivel (USD)**.
6. Configurar la matriz de aprobación y los permisos de usuarios.
7. Desactivar las acciones automatizadas actuales de precios A/B/C/D una vez validado.

---

## 9. API (XML-RPC / JSON-RPC, `execute_kw`)

Todos los modelos se pueden leer / crear / editar con los métodos estándar (`search_read`, `create`, `write`) respetando permisos. Además hay métodos públicos:

```python
import xmlrpc.client
URL, DB, USER, KEY = "https://<instancia>.odoo.com", "<bd>", "<login>", "<api_key>"
uid = xmlrpc.client.ServerProxy(f"{URL}/xmlrpc/2/common").authenticate(DB, USER, KEY, {})
m = xmlrpc.client.ServerProxy(f"{URL}/xmlrpc/2/object", allow_none=True)
x = lambda model, method, *a, **kw: m.execute_kw(DB, uid, KEY, model, method, list(a), kw)
```

### Niveles y reglas
```python
lvl = x("soles.customer.level", "create", {"name": "Gold", "code": "GOLD"})
x("soles.level.rule", "create", {"level_id": lvl, "applies_on": "category", "categ_id": 12,
   "discount_min": 0, "discount_default": 0, "discount_max": 10, "discount_web": 6})
# applies_on: all | category | brand (brand_id) | product_type (product_type_id) | product (product_id)
```

### Niveles del cliente
```python
x("res.partner", "api_set_levels", [partner_id],
  [{"category": "All / Módulos", "level": "GOLD"}, {"category": 15, "level": "Silver"}],
  default_level="BRONZE", replace=True)        # category: id o nombre completo; level: id, nombre o código
x("res.partner", "api_get_levels", [partner_id])  # niveles + excepciones activas
```

### Precio para un cliente
```python
x("soles.pricing.engine", "api_get_price", partner_id, [product_id, ...],
  quantity=1, channel="sale",    # "sale" vendedor | "web" eCommerce
  currency="USD", date=None)
# → [{product_id, sku, currency, list_price, base_price, net_price, source, source_label,
#     level, level_rule_id, exception_id, discount_default, discount_min, discount_max,
#     discount_web, max_equiv_discount}]
```

### Excepciones
```python
vals = {"partner_id": pid, "applies_on": "product", "product_ids": [[6, 0, [sku_id]]],
        "exception_type": "fixed", "fixed_price": 880, "note": "Proyecto X"}
x("soles.partner.exception", "api_check_conflicts", vals)              # simula, no guarda
x("soles.partner.exception", "api_create_exception", vals, resolution="new")
# resolution: "new" (gana la nueva, default) | "existing" | "error" (no crea, devuelve conflictos)
#             | {id_excepcion_existente: "new"|"existing"}
x("soles.partner.exception", "api_activate", [exc_id], resolution="new")   # para borradores
x("soles.partner.exception", "api_cancel", [exc_id])
```

### Cotizaciones y aprobaciones
```python
x("sale.order", "api_get_discount_status", [so_id])     # líneas con origen, rango, desc. real, fuera de rango
x("sale.order", "api_set_line_discounts", [so_id], {str(line_id): 9.5})
x("sale.order", "api_request_approval", [so_id], "justificación")   # envía sin asistente
x("sale.order", "api_reset_discounts", [so_id])
x("soles.approval.request", "api_pending_for_me")       # pendientes del usuario de la API
x("soles.approval.request", "api_approve", [req_id], "comentario")
x("soles.approval.request", "api_reject", [req_id], "motivo obligatorio")
x("soles.approval.request", "api_reassign", [req_id], [user_id], "vacaciones")   # líder del equipo / admin
# Equipos: modelos soles.approval.team / soles.approval.team.member (campo available)
# Tiempos: soles.approval.time.report y soles.approval.step.time.report (read_group / search_read)
```

### Migración de campos existentes
```python
x("soles.field.migration.wizard", "api_migrate", "brand", "x_studio_marca")
x("soles.field.migration.wizard", "api_migrate", "product_type", "x_studio_many2one_field_9no_1k2oe7g64",
  create_missing=True, overwrite=False, run_now=False)   # en cola; run_now=True solo para catálogos chicos
# → {"job_id", "state", "updated", "created", "skipped", "missing"}; seguimiento: soles.field.migration.job
# target: brand | product_type | category
```

### Nivel inicial
```python
x("res.partner", "api_assign_initial_level", "BRONZE", target="both",   # companies | contacts | both
  only_without_level=True, apply_web=True, approve_ecommerce=False, run_now=False)
# → {"job_id", "state", "total", "updated"}; seguimiento: soles.level.assignment.job
```

### Métricas
```python
x("soles.discount.report", "read_group", [("order_state", "=", "sale")],
  ["weighted_discount:sum", "equiv_discount:avg", "amount_list:sum", "discount_amount:sum"],
  ["user_id", "level_id"], lazy=False)
```

### Parámetros del sistema
* `soles_pricing.currency` (USD) – moneda de negociación.
* `soles_pricing.priority_brand` (30), `soles_pricing.priority_product_type` (20), `soles_pricing.priority_category` (10) – prioridad de reglas.
* `soles_pricing.lock_price` (True) – bloqueo del precio unitario.
* `soles_pricing.time_basis` (calendar | working) y `soles_pricing.calendar_id` – base de tiempos.
* `soles_pricing.auto_request_approval` (False) – con `False` (recomendado) el vendedor confirma antes de enviar; con `True` la solicitud se envía sola al guardar.
