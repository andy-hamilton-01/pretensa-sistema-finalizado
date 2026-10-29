"""Generación de PDF (ReportLab) y Excel (openpyxl) con un formato común."""
from io import BytesIO

from django.http import HttpResponse
from django.utils import timezone

AZUL = "#1f4e79"


def _num(v):
    if v is None:
        return ""
    if isinstance(v, float):
        return f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    try:
        from decimal import Decimal

        if isinstance(v, Decimal):
            return _num(float(v))
    except Exception:  # pragma: no cover
        pass
    return str(v)


def pdf(nombre, titulo, secciones, subtitulo="", horizontal=False):
    """secciones: lista de dicts {titulo, texto?, encabezado?, filas?, anchos?}."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import cm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    buffer = BytesIO()
    tam = landscape(A4) if horizontal else A4
    doc = SimpleDocTemplate(buffer, pagesize=tam, leftMargin=1.5 * cm, rightMargin=1.5 * cm, topMargin=1.5 * cm,
                            bottomMargin=1.5 * cm, title=titulo, author="Sistema PRETENSA")
    est = getSampleStyleSheet()
    est["Title"].textColor = colors.HexColor(AZUL)
    pequeno = est["BodyText"].clone("pequeno", fontSize=8, leading=10)
    celda = est["BodyText"].clone("celda", fontSize=7.5, leading=9)
    historia = [Paragraph(titulo, est["Title"])]
    generado = f"Pretensa Ltda. — Planta Mallasilla · Generado el {timezone.localtime():%d/%m/%Y %H:%M}"
    historia.append(Paragraph(f"{subtitulo}<br/>{generado}" if subtitulo else generado, pequeno))
    historia.append(Spacer(1, 0.4 * cm))
    for s in secciones:
        if s.get("titulo"):
            historia.append(Paragraph(s["titulo"], est["Heading3"]))
        if s.get("texto"):
            historia.append(Paragraph(s["texto"], pequeno))
        if s.get("encabezado") is not None:
            filas = [[Paragraph(f"<b>{h}</b>", celda) for h in s["encabezado"]]]
            filas += [[Paragraph(_num(v), celda) for v in fila] for fila in s.get("filas", [])]
            if len(filas) == 1:
                filas.append([Paragraph("Sin registros.", celda)] + [""] * (len(s["encabezado"]) - 1))
            tabla = Table(filas, repeatRows=1, colWidths=s.get("anchos"))
            tabla.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#dbe7f3")),
                ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#9fb3c8")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f6f8fb")]),
            ]))
            historia.append(tabla)
        historia.append(Spacer(1, 0.35 * cm))
    doc.build(historia)
    resp = HttpResponse(buffer.getvalue(), content_type="application/pdf")
    resp["Content-Disposition"] = f'inline; filename="{nombre}.pdf"'
    return resp


def excel(nombre, hojas):
    """hojas: lista de (nombre de hoja, encabezado, filas)."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    libro = Workbook()
    libro.remove(libro.active)
    for titulo, encabezado, filas in hojas:
        hoja = libro.create_sheet(titulo[:31])
        hoja.append(list(encabezado))
        for celda in hoja[1]:
            celda.font = Font(bold=True, color="FFFFFF")
            celda.fill = PatternFill("solid", fgColor="1F4E79")
            celda.alignment = Alignment(wrap_text=True, vertical="center")
        for fila in filas:
            hoja.append([float(v) if hasattr(v, "as_tuple") else v for v in fila])
        for i, h in enumerate(encabezado, 1):
            largo = max([len(str(h))] + [len(str(f[i - 1])) for f in filas[:200] if i - 1 < len(f)])
            hoja.column_dimensions[get_column_letter(i)].width = min(45, max(9, largo + 2))
        hoja.freeze_panes = "A2"
    buffer = BytesIO()
    libro.save(buffer)
    resp = HttpResponse(buffer.getvalue(),
                        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    resp["Content-Disposition"] = f'attachment; filename="{nombre}.xlsx"'
    return resp
