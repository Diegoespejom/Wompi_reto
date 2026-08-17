# Prueba técnica – Ingeniero de Datos (Wompi)

Este repositorio contiene la solución a las partes **2 (Reto práctico)** y **3 (Reto de diseño)**
de la prueba técnica.

```
.
├── transactions_50k.jsonl                 # Archivo de entrada (transacciones)
├── requirements.txt                       # Dependencias del reto práctico
├── src/
│   ├── generate_summary.py                # Script principal (Parte 2)
│   ├── pyparquet_min.py                   # Writer Parquet interno de respaldo (sin dependencias)
│   └── pyparquet_reader_check.py          # Lector mínimo usado solo para auto-validar el writer
├── output/
│   └── transactions_summary.parquet       # Vista de resumen generada (salida del reto)
├── architecture_dynamodb_redshift.pdf     # Diagrama + descripción del pipeline (Parte 3)
└── diseño/
    └── build_diagram.py                   # Script que genera el PDF de arquitectura
```

## Parte 2 – Reto práctico

### Cómo ejecutar

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

python src/generate_summary.py \
    --input transactions_50k.jsonl \
    --output output/transactions_summary.parquet
```

### Qué hace el script

`src/generate_summary.py`:

1. Lee `transactions_50k.jsonl` en streaming (línea por línea, sin cargar todo a memoria).
2. Filtra las transacciones con `status == "APPROVED"`.
3. Agrega por **fecha (día) + BIN**, calculando:
   - `anio`, `mes`, `dia`, `fecha` (derivados de `created_at`)
   - `bin`
   - `transacciones_aprobadas`: conteo de transacciones aprobadas
   - `monto_total_aprobado`: suma de `amount_in_cents` de las transacciones aprobadas, convertida
     a unidades monetarias completas (dividido entre 100)
4. Ordena las filas de salida determinísticamente (`anio, mes, dia, bin`) y las escribe en
   `output/transactions_summary.parquet`.

Sobre el archivo de entrada (50,000 registros, todos tipo `CARD`, sin nulos): el resultado tiene
**21,529 filas** (combinaciones día × BIN con al menos una transacción aprobada), que agregan
**42,427 transacciones aprobadas** por un total de **$19,655,795,249.55**. Estos totales fueron
verificados con un cálculo independiente (`groupby` en Python puro) durante el desarrollo.

### Supuestos

1. **Solo se agregan transacciones `APPROVED`.** El enunciado pide explícitamente "transacciones
   aprobadas" y "monto total aprobado"; no se generan filas para combinaciones día/BIN que solo
   tengan transacciones `DECLINED` o `ERROR`.
2. **La fecha usada es `created_at`** (fecha de creación de la transacción), no `updated_at`.
3. **`amount_in_cents` está en centavos** de la unidad monetaria; se reporta
   `monto_total_aprobado` en unidades monetarias completas (`amount_in_cents / 100`), redondeado
   a 2 decimales. La suma se acumula en centavos (enteros) internamente para evitar errores de
   redondeo de punto flotante, y solo se divide entre 100 al final.
4. El **BIN** se toma de `payment_method_type.extra.bin`. En este archivo todas las transacciones
   son de tipo `CARD`; si apareciera un método de pago sin BIN, el registro se descarta (se loguea
   como advertencia) en vez de detener el proceso.
5. Registros con JSON inválido o con `created_at`/`bin`/`amount_in_cents` faltantes se descartan y
   se contabilizan como "omitidos" en el log final. En el archivo de entrada real no se encontró
   ningún caso (0 registros omitidos).
6. **Idempotencia**: el script no mantiene estado incremental; siempre recalcula la agregación
   completa a partir del archivo de entrada y ordena las filas de salida de forma determinística.
   Se verificó que ejecutar el script dos veces sobre el mismo insumo produce un archivo de salida
   idéntico (mismo hash MD5).

### Nota sobre la generación del archivo Parquet

El entorno en el que se construyó y probó esta solución no tuvo acceso a internet para instalar
`pyarrow`. Por eso el script sigue esta estrategia, pensada para funcionar en cualquier entorno:

- **Ruta principal (recomendada):** si `pandas`/`pyarrow` están disponibles, el script los usa
  (`df.to_parquet(..., engine="pyarrow")`). Esta es la forma estándar y la que se espera usar en
  un entorno normal con acceso a `pip`.
- **Respaldo automático:** si `pyarrow` no está instalado, el script cae automáticamente en un
  writer Parquet interno y sin dependencias (`src/pyparquet_min.py`), que implementa a mano el
  subconjunto de la especificación de Apache Parquet necesario (Thrift Compact Protocol para el
  footer de metadata, encoding `PLAIN`, un único row group, sin compresión). El archivo entregado
  en `output/transactions_summary.parquet` fue generado con este writer de respaldo y fue
  validado: se decodificó de vuelta (`pyparquet_reader_check.py`) y sus totales agregados se
  contrastaron exitosamente contra un cálculo independiente en Python puro.
- En un entorno con `pyarrow` instalado, basta con `pip install -r requirements.txt` y el script
  usará automáticamente la ruta principal (pandas/pyarrow) sin ningún cambio de código.

## Parte 3 – Reto de diseño

Ver [`architecture_dynamodb_redshift.pdf`](architecture_dynamodb_redshift.pdf):

- **Página 1:** diagrama de arquitectura del pipeline `DynamoDB -> Redshift`.
- **Páginas 2–3:** descripción del pipeline, decisiones de diseño y supuestos (frecuencia de
  carga, modo de procesamiento, formato y compresión, seguridad, idempotencia y observabilidad).

Resumen de la arquitectura propuesta:

`DynamoDB → DynamoDB Streams (CDC) → Lambda + Firehose → S3 (raw, JSON) → AWS Glue (batch diario:
dedup/tipado/Parquet+Snappy) → S3 (curated) → Redshift COPY a staging → MERGE/UPSERT a tablas de
analítica → BI/Dashboards`, orquestado con EventBridge Scheduler y Step Functions, catalogado con
AWS Glue Data Catalog, y monitoreado con CloudWatch + SNS.

El script que genera el PDF (`diseño/build_diagram.py`, con `reportlab`) se incluye por
trazabilidad, pero el entregable relevante para la evaluación es el PDF ya generado.
