#!/usr/bin/env python3
"""
Wompi - Prueba técnica Ingeniero de Datos - Parte 2: Reto práctico
--------------------------------------------------------------------
Genera una vista de resumen (agregada) a partir de un archivo de transacciones
en formato JSON Lines (transactions_50k.jsonl) y la guarda en formato Parquet.

Agregación: por día (fecha de la transacción) + BIN, calculando:
  - anio, mes, dia_del_mes, fecha (derivados de created_at)
  - bin
  - transacciones_aprobadas (conteo de transacciones con status == APPROVED)
  - monto_total_aprobado (suma de amount_in_cents / 100 para status == APPROVED)

Uso:
    python generate_summary.py \
        --input transactions_50k.jsonl \
        --output output/transactions_summary.parquet

Supuestos (ver README.md para el detalle completo):
  1. Solo se consideran "aprobadas" las transacciones con status == "APPROVED".
  2. La fecha usada es created_at (fecha en que se creó/inició la transacción),
     no updated_at.
  3. amount_in_cents está en centavos de la unidad monetaria; se reporta
     monto_total_aprobado en unidades monetarias completas (centavos / 100).
  4. El BIN se toma de payment_method_type.extra.bin. Solo existen transacciones
     tipo CARD en el archivo de entrada; si apareciera un tipo de pago sin BIN,
     el registro se descarta y se reporta en el log.
  5. Filas con JSON inválido, sin created_at o sin bin se descartan y se
     contabilizan como "registros omitidos" al final de la ejecución (no se
     detiene el proceso).
  6. Idempotencia: el script recalcula siempre la agregación completa desde el
     archivo de entrada y ordena determinísticamente las filas de salida
     (por anio, mes, dia_del_mes, bin), de modo que ejecutarlo dos veces sobre
     el mismo insumo produce exactamente el mismo archivo de salida (mismo
     contenido byte a byte en los datos; ver nota sobre metadata en el README).
"""
import argparse
import json
import logging
import os
import sys
from collections import defaultdict
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
log = logging.getLogger("generate_summary")

APPROVED_STATUS = "APPROVED"


def parse_args():
    parser = argparse.ArgumentParser(description="Genera vista resumen de transacciones en Parquet.")
    parser.add_argument("--input", default="transactions_50k.jsonl", help="Ruta del archivo JSONL de entrada.")
    parser.add_argument("--output", default="output/transactions_summary.parquet", help="Ruta del archivo Parquet de salida.")
    return parser.parse_args()


def iter_records(path):
    """Generador que lee el archivo JSONL línea por línea (streaming, apto para archivos grandes)."""
    with open(path, "r", encoding="utf-8") as f:
        for line_num, line in enumerate(f, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                yield line_num, json.loads(line)
            except json.JSONDecodeError as e:
                log.warning("Línea %s: JSON inválido, se omite (%s)", line_num, e)
                yield line_num, None


def aggregate(input_path):
    """
    Recorre el archivo de entrada y agrega, por (fecha, bin), el conteo y monto
    de transacciones aprobadas.
    Retorna: dict[(anio, mes, dia, bin)] -> {"count": int, "sum_cents": int}
    """
    agg = defaultdict(lambda: {"count": 0, "sum_cents": 0})

    total = 0
    approved = 0
    skipped = 0

    for line_num, record in iter_records(input_path):
        total += 1
        if record is None:
            skipped += 1
            continue

        status = record.get("status")
        created_at = record.get("created_at")
        amount_in_cents = record.get("amount_in_cents")
        pmt = record.get("payment_method_type") or {}
        extra = pmt.get("extra") or {}
        bin_ = extra.get("bin")

        if status != APPROVED_STATUS:
            continue  # solo agregamos transacciones aprobadas

        if not created_at or not bin_ or amount_in_cents is None:
            log.warning(
                "Línea %s: transacción APPROVED con datos incompletos, se omite (created_at=%s, bin=%s, amount=%s)",
                line_num, created_at, bin_, amount_in_cents,
            )
            skipped += 1
            continue

        try:
            dt = datetime.strptime(created_at[:19], "%Y-%m-%d %H:%M:%S")
        except ValueError:
            log.warning("Línea %s: created_at con formato inesperado (%s), se omite", line_num, created_at)
            skipped += 1
            continue

        key = (dt.year, dt.month, dt.day, bin_)
        agg[key]["count"] += 1
        agg[key]["sum_cents"] += int(amount_in_cents)
        approved += 1

    log.info("Registros leídos: %s | aprobados agregados: %s | omitidos: %s", total, approved, skipped)
    return agg


def build_columns(agg):
    """Convierte el dict agregado en columnas ordenadas determinísticamente."""
    rows = []
    for (anio, mes, dia, bin_), vals in agg.items():
        fecha = f"{anio:04d}-{mes:02d}-{dia:02d}"
        rows.append((anio, mes, dia, fecha, bin_, vals["count"], round(vals["sum_cents"] / 100, 2)))

    # Orden determinístico -> garantiza idempotencia del archivo de salida
    rows.sort(key=lambda r: (r[0], r[1], r[2], r[4]))

    anios = [r[0] for r in rows]
    meses = [r[1] for r in rows]
    dias = [r[2] for r in rows]
    fechas = [r[3] for r in rows]
    bins_ = [r[4] for r in rows]
    counts = [r[5] for r in rows]
    montos = [r[6] for r in rows]

    return rows, anios, meses, dias, fechas, bins_, counts, montos


def write_output(output_path, rows, anios, meses, dias, fechas, bins_, counts, montos):
    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)

    try:
        import pandas as pd
        df = pd.DataFrame({
            "anio": anios,
            "mes": meses,
            "dia": dias,
            "fecha": fechas,
            "bin": bins_,
            "transacciones_aprobadas": counts,
            "monto_total_aprobado": montos,
        })
        df.to_parquet(output_path, index=False, engine="pyarrow")
        log.info("Archivo Parquet escrito con pandas/pyarrow: %s", output_path)
        return
    except Exception as e:
        log.warning(
            "No fue posible usar pandas/pyarrow (%s). Se usa el writer Parquet "
            "puro-Python incluido en este repo (src/pyparquet_min.py) como respaldo.",
            e,
        )

    from pyparquet_min import (
        write_parquet,
        PARQUET_TYPE_INT32,
        PARQUET_TYPE_INT64,
        PARQUET_TYPE_DOUBLE,
        PARQUET_TYPE_BYTE_ARRAY,
    )

    columns = [
        ("anio", PARQUET_TYPE_INT32, anios),
        ("mes", PARQUET_TYPE_INT32, meses),
        ("dia", PARQUET_TYPE_INT32, dias),
        ("fecha", PARQUET_TYPE_BYTE_ARRAY, fechas),
        ("bin", PARQUET_TYPE_BYTE_ARRAY, bins_),
        ("transacciones_aprobadas", PARQUET_TYPE_INT64, counts),
        ("monto_total_aprobado", PARQUET_TYPE_DOUBLE, montos),
    ]
    write_parquet(output_path, columns, len(rows))
    log.info("Archivo Parquet escrito con writer interno (pure-python): %s", output_path)


def main():
    args = parse_args()
    log.info("Leyendo transacciones desde: %s", args.input)
    agg = aggregate(args.input)
    rows, anios, meses, dias, fechas, bins_, counts, montos = build_columns(agg)
    log.info("Filas agregadas (día x BIN) en la vista de resumen: %s", len(rows))
    write_output(args.output, rows, anios, meses, dias, fechas, bins_, counts, montos)
    log.info("Proceso finalizado correctamente.")


if __name__ == "__main__":
    main()
