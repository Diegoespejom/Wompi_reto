#!/usr/bin/env python3
"""Genera el diagrama de arquitectura (DynamoDB -> Redshift) en PDF usando reportlab."""
from reportlab.lib.pagesizes import landscape, letter
from reportlab.pdfgen import canvas
from reportlab.lib.colors import HexColor
from reportlab.lib.units import mm

PAGE_W, PAGE_H = landscape(letter)

# Paleta (coherente con Wompi: negro/verde)
INK = HexColor("#1A1A1A")
MUTED = HexColor("#5F5F5A")
GREEN = HexColor("#0F6E56")
GREEN_LIGHT = HexColor("#E1F5EE")
AMBER = HexColor("#854F0B")
AMBER_LIGHT = HexColor("#FAEEDA")
BLUE = HexColor("#185FA5")
BLUE_LIGHT = HexColor("#E6F1FB")
GRAY_LIGHT = HexColor("#F1EFE8")
GRAY_BORDER = HexColor("#B4B2A9")
WHITE = HexColor("#FFFFFF")


def rounded_box(c, x, y, w, h, r, fill, stroke, text_lines, title_color, sub_color=None, title_size=10.5, sub_size=8):
    c.saveState()
    c.setFillColor(fill)
    c.setStrokeColor(stroke)
    c.setLineWidth(1)
    c.roundRect(x, y, w, h, r, fill=1, stroke=1)
    c.restoreState()

    n = len(text_lines)
    line_h = 12
    total_h = n * line_h
    start_y = y + h / 2 + total_h / 2 - line_h + 2

    for i, (txt, is_title) in enumerate(text_lines):
        c.setFont("Helvetica-Bold" if is_title else "Helvetica", title_size if is_title else sub_size)
        c.setFillColor(title_color if is_title else (sub_color or title_color))
        c.drawCentredString(x + w / 2, start_y - i * line_h, txt)


def arrow(c, x1, y1, x2, y2, color=INK, width=1.1, dash=None, label=None, label_dy=8):
    c.saveState()
    c.setStrokeColor(color)
    c.setLineWidth(width)
    if dash:
        c.setDash(dash, 0)
    c.line(x1, y1, x2, y2)
    # cabeza de flecha simple
    import math
    ang = math.atan2(y2 - y1, x2 - x1)
    ah = 5.5
    a1x = x2 - ah * math.cos(ang - 0.4)
    a1y = y2 - ah * math.sin(ang - 0.4)
    a2x = x2 - ah * math.cos(ang + 0.4)
    a2y = y2 - ah * math.sin(ang + 0.4)
    p = c.beginPath()
    p.moveTo(x2, y2)
    p.lineTo(a1x, a1y)
    p.lineTo(a2x, a2y)
    p.close()
    c.setFillColor(color)
    c.drawPath(p, fill=1, stroke=0)
    c.restoreState()
    if label:
        c.saveState()
        c.setFont("Helvetica", 7.6)
        c.setFillColor(MUTED)
        mx, my = (x1 + x2) / 2, (y1 + y2) / 2 + label_dy
        c.drawCentredString(mx, my, label)
        c.restoreState()


def small_tag(c, x, y, w, h, text, fill, text_color):
    c.saveState()
    c.setFillColor(fill)
    c.roundRect(x, y, w, h, 4, fill=1, stroke=0)
    c.setFont("Helvetica-Bold", 7.2)
    c.setFillColor(text_color)
    c.drawCentredString(x + w / 2, y + h / 2 - 2.5, text)
    c.restoreState()


def build():
    c = canvas.Canvas("architecture_dynamodb_redshift.pdf", pagesize=landscape(letter))

    # ---------- PÁGINA 1: DIAGRAMA ----------
    c.setFillColor(INK)
    c.setFont("Helvetica-Bold", 16)
    c.drawString(30 * mm, PAGE_H - 18 * mm, "Wompi · Reto de diseño")
    c.setFont("Helvetica", 10.5)
    c.setFillColor(MUTED)
    c.drawString(30 * mm, PAGE_H - 24 * mm, "Pipeline end-to-end: DynamoDB (operacional) -> Redshift (analítica)")

    top = PAGE_H - 40 * mm
    box_h = 26 * mm
    row_y = top - box_h

    # --- Fila de ingesta / CDC ---
    x = 20 * mm
    w1 = 34 * mm
    rounded_box(c, x, row_y, w1, box_h, 4, BLUE_LIGHT, BLUE,
                [("DynamoDB", True), ("(tablas operacionales)", False)], BLUE, MUTED)
    x1c = x + w1

    x2 = x1c + 14 * mm
    w2 = 34 * mm
    rounded_box(c, x2, row_y, w2, box_h, 4, BLUE_LIGHT, BLUE,
                [("DynamoDB Streams", True), ("captura CDC (insert/update)", False)], BLUE, MUTED)
    arrow(c, x1c, row_y + box_h / 2, x2, row_y + box_h / 2)

    x3 = x2 + w2 + 14 * mm
    w3 = 34 * mm
    rounded_box(c, x3, row_y, w3, box_h, 4, GREEN_LIGHT, GREEN,
                [("Lambda + Firehose", True), ("transforma y entrega", False)], GREEN, MUTED)
    arrow(c, x2 + w2, row_y + box_h / 2, x3, row_y + box_h / 2)

    x4 = x3 + w3 + 14 * mm
    w4 = 34 * mm
    rounded_box(c, x4, row_y, w4, box_h, 4, GRAY_LIGHT, GRAY_BORDER,
                [("S3 - raw zone", True), ("JSON crudo, particionado", False), ("por fecha (yyyy/mm/dd)", False)],
                INK, MUTED)
    arrow(c, x3 + w3, row_y + box_h / 2, x4, row_y + box_h / 2)

    # --- Segunda fila: ETL batch diario + curated + redshift (izq -> der, más angosta) ---
    row2_y = row_y - 46 * mm
    gap2 = 9 * mm

    x5 = 20 * mm
    w5 = 32 * mm
    rounded_box(c, x5, row2_y, w5, box_h, 4, AMBER_LIGHT, AMBER,
                [("AWS Glue Job", True), ("dedup + tipado", False), ("-> Parquet", False)],
                AMBER, MUTED, title_size=9.3, sub_size=7.2)
    # conector en escuadra desde S3 raw zone (fila 1) hasta Glue (fila 2)
    mid_y = row_y - 20 * mm
    s3_cx = x4 + w4 / 2
    glue_cx = x5 + w5 / 2
    arrow(c, s3_cx, row_y, s3_cx, mid_y, dash=None)
    c.saveState()
    c.setStrokeColor(INK)
    c.setLineWidth(1.1)
    c.line(s3_cx, mid_y, glue_cx, mid_y)
    c.restoreState()
    arrow(c, glue_cx, mid_y, glue_cx, row2_y + box_h, label="disparo diario (EventBridge)", label_dy=6)

    x6 = x5 + w5 + gap2
    w6 = 32 * mm
    rounded_box(c, x6, row2_y, w6, box_h, 4, GRAY_LIGHT, GRAY_BORDER,
                [("S3 curated", True), ("Parquet+Snappy", False), ("por fecha", False)],
                INK, MUTED, title_size=9.3, sub_size=7.2)
    arrow(c, x5 + w5, row2_y + box_h / 2, x6, row2_y + box_h / 2)

    x7 = x6 + w6 + gap2
    w7 = 32 * mm
    rounded_box(c, x7, row2_y, w7, box_h, 4, GREEN_LIGHT, GREEN,
                [("Redshift COPY", True), ("staging +", False), ("MERGE/UPSERT", False)],
                GREEN, MUTED, title_size=9.3, sub_size=7.2)
    arrow(c, x6 + w6, row2_y + box_h / 2, x7, row2_y + box_h / 2)

    x8 = x7 + w7 + gap2
    w8 = 32 * mm
    rounded_box(c, x8, row2_y, w8, box_h, 4, BLUE_LIGHT, BLUE,
                [("Redshift", True), ("tablas de", False), ("analítica", False)],
                BLUE, MUTED, title_size=9.3, sub_size=7.2)
    arrow(c, x7 + w7, row2_y + box_h / 2, x8, row2_y + box_h / 2)

    x9 = x8 + w8 + gap2
    w9 = 32 * mm
    rounded_box(c, x9, row2_y, w9, box_h, 4, GRAY_LIGHT, GRAY_BORDER,
                [("BI / Dashboards", True), ("QuickSight,", False), ("modelos", False)],
                INK, MUTED, title_size=9.3, sub_size=7.2)
    arrow(c, x8 + w8, row2_y + box_h / 2, x9, row2_y + box_h / 2)

    # --- Capa de soporte: Glue Data Catalog + orquestación + monitoreo ---
    support_y = row2_y - 26 * mm
    sx = 20 * mm
    sw = x9 + w9 - sx
    sh = 18 * mm
    c.saveState()
    c.setStrokeColor(GRAY_BORDER)
    c.setDash([3, 2], 0)
    c.setLineWidth(0.8)
    c.roundRect(sx, support_y, sw, sh, 4, fill=0, stroke=1)
    c.restoreState()
    c.setFont("Helvetica-Bold", 8.5)
    c.setFillColor(MUTED)
    c.drawString(sx + 4 * mm, support_y + sh - 6 * mm, "Orquestación y gobierno")
    c.setFont("Helvetica", 7.3)
    c.drawString(sx + 4 * mm, support_y + sh - 11.5 * mm,
                 "EventBridge Scheduler (trigger diario)  ·  Glue Data Catalog (esquema/particiones)  ·  "
                 "Step Functions (orquesta/reintenta)")
    c.drawString(sx + 4 * mm, support_y + sh - 16 * mm,
                 "CloudWatch + SNS (monitoreo y alertas)  ·  IAM least-privilege + KMS (cifrado en tránsito y reposo)")

    # Leyenda de colores
    leg_y = support_y - 12 * mm
    small_tag(c, sx, leg_y, 26 * mm, 6 * mm, "Origen / consumo", BLUE_LIGHT, BLUE)
    small_tag(c, sx + 30 * mm, leg_y, 20 * mm, 6 * mm, "Cómputo", GREEN_LIGHT, GREEN)
    small_tag(c, sx + 54 * mm, leg_y, 20 * mm, 6 * mm, "ETL batch", AMBER_LIGHT, AMBER)
    small_tag(c, sx + 78 * mm, leg_y, 26 * mm, 6 * mm, "Almacenamiento", GRAY_LIGHT, INK)

    c.setFont("Helvetica-Oblique", 7.5)
    c.setFillColor(MUTED)
    c.drawString(sx, 10 * mm, "Diagrama de arquitectura · Prueba técnica Ingeniero de Datos · Wompi")

    c.showPage()

    # ---------- PÁGINA 2: DESCRIPCIÓN DEL PIPELINE ----------
    c.setFillColor(INK)
    c.setFont("Helvetica-Bold", 16)
    c.drawString(20 * mm, PAGE_H - 18 * mm, "Descripción del pipeline")

    body_x = 20 * mm
    body_w = PAGE_W - 40 * mm
    bottom_margin = 16 * mm
    y = PAGE_H - 30 * mm

    def new_page(y):
        c.showPage()
        c.setFillColor(INK)
        c.setFont("Helvetica-Bold", 13)
        c.drawString(body_x, PAGE_H - 18 * mm, "Descripción del pipeline (cont.)")
        return PAGE_H - 30 * mm

    def ensure_space(y, needed):
        if y - needed < bottom_margin:
            return new_page(y)
        return y

    def h2(text, y):
        y = ensure_space(y, 14 * mm)
        c.setFont("Helvetica-Bold", 11)
        c.setFillColor(GREEN)
        c.drawString(body_x, y, text)
        return y - 6 * mm

    def bullet(text, y, indent=0):
        max_chars = 118 - indent * 8
        words = text.split()
        line = ""
        lines = []
        for wd in words:
            trial = (line + " " + wd).strip()
            if len(trial) > max_chars:
                lines.append(line)
                line = wd
            else:
                line = trial
        if line:
            lines.append(line)

        needed = len(lines) * 4.6 * mm + 2.6 * mm
        y = ensure_space(y, needed)

        c.setFont("Helvetica", 9)
        c.setFillColor(INK)
        c.drawString(body_x + indent * mm + 3 * mm, y, "•")
        for i, ln in enumerate(lines):
            c.drawString(body_x + indent * mm + 7 * mm, y - i * 4.6 * mm, ln)
        return y - (len(lines)) * 4.6 * mm - 2.6 * mm

    y = h2("1. Captura de cambios (CDC)", y)
    y = bullet("DynamoDB Streams captura cada INSERT/UPDATE/DELETE de las tablas operacionales en near real time, sin impactar el rendimiento de la aplicación transaccional.", y)
    y = bullet("Una función Lambda procesa cada registro del stream y lo entrega a Amazon Data Firehose, que hace buffering (por tamaño/tiempo) y entrega archivos a S3.", y)
    y -= 2 * mm

    y = h2("2. Zona raw en S3", y)
    y = bullet("Los datos crudos se almacenan en S3 particionados por fecha (yyyy/mm/dd) en el formato nativo del stream (JSON), preservando el dato tal como llegó (principio de \"fuente de verdad\" inmutable) para poder reprocesar si es necesario.", y)
    y -= 2 * mm

    y = h2("3. Transformación batch (AWS Glue)", y)
    y = bullet("Un job de AWS Glue, disparado diariamente por EventBridge Scheduler, lee la zona raw del día, deduplica (usando el último evento por llave primaria), tipa las columnas según el Data Catalog y convierte a formato Parquet comprimido con Snappy.", y)
    y = bullet("Se eligió Parquet + Snappy porque: (a) es un formato columnar, ideal para las cargas analíticas de Redshift/Spectrum; (b) reduce significativamente el tamaño en disco y el costo de I/O frente a JSON/CSV; (c) Snappy prioriza velocidad de compresión/descompresión sobre tasa de compresión, adecuado para pipelines batch con SLA diario.", y)
    y -= 2 * mm

    y = h2("4. Zona curated en S3 y carga a Redshift", y)
    y = bullet("El resultado del job de Glue se guarda en una zona \"curated\" de S3, también particionada por fecha, y registrada en el Glue Data Catalog para poder consultarse también vía Redshift Spectrum si se requiere análisis ad-hoc sin cargar a Redshift.", y)
    y = bullet("Un COPY de Redshift carga los archivos Parquet nuevos del día a una tabla de staging. Luego un MERGE (UPSERT) actualizado por llave primaria concilia inserciones/actualizaciones contra la tabla final de analítica, evitando duplicados y garantizando idempotencia si el proceso se reejecuta.", y)
    y -= 2 * mm

    y = h2("5. Consumo", y)
    y = bullet("Los equipos de analítica consultan directamente las tablas de Redshift para dashboards, modelos y reportes diarios (por ejemplo con QuickSight u otra herramienta de BI conectada por JDBC/ODBC).", y)
    y -= 2 * mm

    y = h2("Supuestos y decisiones de diseño", y)
    y = bullet("Frecuencia de carga: batch diario (acorde al requerimiento de \"reportes diarios\"). Si el negocio necesitara analítica casi en tiempo real, se podría sustituir el job de Glue diario por un consumidor continuo de Kinesis Data Firehose con transformación en streaming (Lambda) y micro-batches de carga a Redshift cada pocos minutos; la arquitectura de captura (DynamoDB Streams) es la misma en ambos casos.", y)
    y = bullet("Modo de procesamiento: batch (no streaming puro) porque simplifica el control de calidad, deduplicación y reprocesos, y es suficiente para el SLA diario solicitado.", y)
    y = bullet("Formato y compresión: Parquet columnar + Snappy en las dos zonas de S3 (raw se deja en JSON para trazabilidad exacta del cambio; curated ya en Parquet listo para analítica).", y)
    y = bullet("Seguridad: cifrado en tránsito (TLS) y en reposo (KMS) en S3 y Redshift, roles IAM de mínimo privilegio por componente, y credenciales de Redshift gestionadas vía IAM roles (no usuarios hardcodeados).", y)
    y = bullet("Idempotencia y resiliencia: el particionado por fecha permite reprocesar un día específico sin afectar el resto; el MERGE en Redshift por llave primaria hace que reejecutar una carga no genere duplicados.", y)
    y = bullet("Observabilidad: CloudWatch Metrics/Logs en cada etapa (Lambda, Glue, Firehose) y alertas SNS ante fallos del job diario o retrasos en el SLA.", y)

    c.showPage()
    c.save()
    print("PDF generado: architecture_dynamodb_redshift.pdf")


if __name__ == "__main__":
    build()
