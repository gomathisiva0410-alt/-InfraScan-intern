from __future__ import annotations
import csv
import io
import json
from pathlib import Path
from typing import Any
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Image as RLImage, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models.entities import Asset, Inspection, Report, UploadedImage
from app.services.analysis_service import build_analysis_response

settings = get_settings()


def build_report_dict(db: Session, inspection_id: str) -> dict[str, Any]:
    insp = db.query(Inspection).filter(Inspection.id == inspection_id).first()
    if not insp:
        raise ValueError("Inspection not found.")
    asset = db.query(Asset).filter(Asset.id == insp.asset_id).first()
    analysis = build_analysis_response(db, insp.id)

    report = db.query(Report).filter(Report.inspection_id == insp.id).first()
    report_id = report.id if report else f"RPT-{insp.id.replace('INS-', '')}"

    return {
        "reportId": report_id,
        "inspectionId": insp.id,
        "assetId": insp.asset_id,
        "assetName": asset.name if asset else "",
        "assetType": asset.type if asset else "",
        "location": asset.location if asset else "",
        "latitude": asset.lat if asset else None,
        "longitude": asset.lng if asset else None,
        "date": insp.date,
        "inspector": insp.inspector,
        "status": insp.status,
        "severity": insp.severity,
        "priority": insp.priority,
        "confidence": insp.confidence,
        "modelVersion": analysis.get("modelVersion", insp.model_version),
        "reviewStatus": insp.review_status,
        "crackDensityPct": analysis.get("crackDensityPct", 0.0),
        "calibrated": analysis.get("calibrated", False),
        "cracks": analysis.get("cracks", []),
        "surfaceDamage": analysis.get("surfaceDamage", []),
        "severityRationale": analysis.get("severityRationale", []),
        "images": analysis.get("images"),
        "disclaimer": "Image-based decision support only; not a structural safety evaluation. Qualified engineering review is required.",
    }


def export_report_json(report: dict[str, Any]) -> bytes:
    return json.dumps(report, indent=2).encode("utf-8")


def export_report_csv(report: dict[str, Any]) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "reportId", "inspectionId", "assetId", "assetName", "assetType", "location",
        "date", "inspector", "severity", "priority", "crackDensityPct",
        "crackId", "crackType", "lengthPx", "avgWidthPx", "maxWidthPx", "areaPx", "orientationDeg",
        "confidence", "modelVersion", "reviewStatus",
    ])
    cracks = report.get("cracks") or [{}]
    for c in cracks:
        writer.writerow([
            report["reportId"],
            report["inspectionId"],
            report["assetId"],
            report["assetName"],
            report["assetType"],
            report["location"],
            report["date"],
            report["inspector"],
            report["severity"],
            report["priority"],
            report["crackDensityPct"],
            c.get("id", ""),
            c.get("type", "None"),
            c.get("lengthPx", 0),
            c.get("avgWidthPx", 0),
            c.get("maxWidthPx", 0),
            c.get("areaPx", 0),
            c.get("orientationDeg", 0),
            c.get("confidence") if c.get("confidence") is not None else "N/A",
            report["modelVersion"],
            report["reviewStatus"],
        ])
    return buf.getvalue().encode("utf-8")


def export_report_excel(report: dict[str, Any]) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Inspection Summary"

    header_fill = PatternFill(start_color="16232E", end_color="16232E", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True)

    summary_rows = [
        ("Report ID", report["reportId"]),
        ("Inspection ID", report["inspectionId"]),
        ("Infrastructure ID", report["assetId"]),
        ("Infrastructure Name", report["assetName"]),
        ("Infrastructure Type", report["assetType"]),
        ("Location", report["location"]),
        ("Inspection Date", report["date"]),
        ("Inspector", report["inspector"]),
        ("Severity", report["severity"]),
        ("Maintenance Priority", report["priority"]),
        ("Crack Density (%)", report["crackDensityPct"]),
        ("Model Version", report["modelVersion"]),
        ("Engineer Review Status", report["reviewStatus"]),
        ("Disclaimer", report["disclaimer"]),
    ]
    ws.append(["Field", "Value"])
    for cell in ws[1]:
        cell.fill = header_fill
        cell.font = header_font
    for k, v in summary_rows:
        ws.append([k, str(v)])
    ws.column_dimensions["A"].width = 28
    ws.column_dimensions["B"].width = 65

    ws2 = wb.create_sheet("Crack Measurements")
    headers = ["Crack #", "Type", "Length (px)", "Avg Width (px)", "Max Width (px)", "Area (px^2)", "Orientation (deg)", "Confidence"]
    ws2.append(headers)
    for cell in ws2[1]:
        cell.fill = header_fill
        cell.font = header_font
    for c in report.get("cracks", []):
        ws2.append([
            c.get("id"),
            c.get("type"),
            c.get("lengthPx"),
            c.get("avgWidthPx"),
            c.get("maxWidthPx"),
            c.get("areaPx"),
            c.get("orientationDeg"),
            c.get("confidence") if c.get("confidence") is not None else "N/A (heuristic)",
        ])

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def export_report_pdf(db: Session, report: dict[str, Any]) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=15 * mm, bottomMargin=15 * mm)
    styles = getSampleStyleSheet()
    story = []

    story.append(Paragraph(f"<b>InfraScan Inspection Report: {report['reportId']}</b>", styles["Title"]))
    story.append(Paragraph(f"Inspection {report['inspectionId']} · {report['assetName']} ({report['assetId']})", styles["Normal"]))
    story.append(Spacer(1, 8))

    meta_data = [
        ["Infrastructure ID", report["assetId"], "Type", report["assetType"]],
        ["Location", report["location"], "Date", report["date"]],
        ["Inspector", report["inspector"], "Model Version", report["modelVersion"]],
        ["Severity", report["severity"], "Priority", report["priority"]],
        ["Crack Density", f"{report['crackDensityPct']}%", "Review Status", report["reviewStatus"]],
    ]
    t = Table(meta_data, colWidths=[32 * mm, 55 * mm, 32 * mm, 55 * mm])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#eef2f6")),
        ("BACKGROUND", (2, 0), (2, -1), colors.HexColor("#eef2f6")),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]))
    story.append(t)
    story.append(Spacer(1, 10))

    # Embed visual images if available on disk
    img_rec = (
        db.query(UploadedImage)
        .filter(UploadedImage.inspection_id == report["inspectionId"])
        .order_by(UploadedImage.id.desc())
        .first()
    )
    if img_rec:
        vis_cells = []
        vis_labels = []
        for label, rel in [
            ("Original", img_rec.stored_path),
            ("Detection Overlay", img_rec.overlay_path),
            ("Response Heatmap", img_rec.heatmap_path),
        ]:
            if rel:
                p = Path(settings.STORAGE_DIR) / rel
                if p.exists():
                    vis_cells.append(RLImage(str(p), width=54 * mm, height=40 * mm))
                    vis_labels.append(label)
        if vis_cells:
            story.append(Paragraph("<b>Analysis Visualizations</b>", styles["Heading3"]))
            img_tbl = Table([vis_cells, vis_labels])
            img_tbl.setStyle(TableStyle([("ALIGN", (0, 0), (-1, -1), "CENTER"), ("FONTSIZE", (0, 1), (-1, 1), 8)]))
            story.append(img_tbl)
            story.append(Spacer(1, 10))

    story.append(Paragraph("<b>Detected Cracks & Measurements</b>", styles["Heading3"]))
    cracks = report.get("cracks", [])
    if cracks:
        unit = "mm" if report.get("calibrated") else "px"
        rows = [["#", "Type", f"Length ({unit})", f"Avg W ({unit})", f"Max W ({unit})", "Angle", "Confidence"]]
        for c in cracks[:15]:
            conf_str = f"{round(c['confidence'] * 100)}%" if c.get("confidence") is not None else "N/A (heuristic)"
            rows.append([
                str(c.get("id")),
                c.get("type", ""),
                str(c.get("lengthMm") if report.get("calibrated") else c.get("lengthPx")),
                str(c.get("avgWidthMm") if report.get("calibrated") else c.get("avgWidthPx")),
                str(c.get("maxWidthMm") if report.get("calibrated") else c.get("maxWidthPx")),
                f"{c.get('orientationDeg', 0)}°",
                conf_str,
            ])
        ct = Table(rows, colWidths=[10 * mm, 42 * mm, 24 * mm, 24 * mm, 24 * mm, 18 * mm, 32 * mm])
        ct.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#16232e")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
            ("FONTSIZE", (0, 0), (-1, -1), 8),
        ]))
        story.append(ct)
    else:
        story.append(Paragraph("No crack regions detected.", styles["Normal"]))

    story.append(Spacer(1, 10))
    story.append(Paragraph(f"<b>Engineering Notice:</b> {report['disclaimer']}", styles["Normal"]))
    doc.build(story)
    return buf.getvalue()
