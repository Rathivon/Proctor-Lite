import os
import base64
from datetime import datetime
from typing import Dict, Any, List, Optional, Tuple

def generate_report_html(session: Dict[str, Any], events: List[Dict[str, Any]], base_dir: str = ".") -> str:
    """Generates a standalone HTML report with inline styles and base64 evidence images."""
    
    # Calculate duration
    started = session.get("started_at", "")
    ended = session.get("ended_at", "")
    duration_str = "N/A"
    if started and ended:
        try:
            t1 = datetime.fromisoformat(started)
            t2 = datetime.fromisoformat(ended)
            secs = int((t2 - t1).total_seconds())
            mins, s = divmod(secs, 60)
            duration_str = f"{mins}m {s}s"
        except Exception:
            duration_str = "In Progress / Unknown"

    # Summarize violations by type
    violation_summary = {}
    for ev in events:
        ev_type = ev.get("type", "unknown")
        violation_summary[ev_type] = violation_summary.get(ev_type, 0) + 1

    # Format event rows with embedded base64 evidence thumbnails if available
    event_rows_html = ""
    for ev in events:
        ev_type = ev.get("type", "")
        sev = ev.get("severity", "low")
        ts = ev.get("timestamp", "")
        detail = ev.get("detail", "")
        img_path = ev.get("evidence_path", "")

        thumb_html = "None"
        if img_path:
            # Read evidence bytes from local disk OR Cloudflare R2 S3 adapter
            raw_img = None
            rel_path = img_path.lstrip("/")
            full_path = os.path.join(base_dir, rel_path)
            if os.path.isfile(full_path):
                try:
                    with open(full_path, "rb") as f:
                        raw_img = f.read()
                except Exception:
                    raw_img = None
            if raw_img is None:
                try:
                    from backend.app.core.storage import evidence_storage
                    raw_img = evidence_storage.get_bytes(rel_path)
                except Exception:
                    raw_img = None

            if raw_img:
                b64_data = base64.b64encode(raw_img).decode("utf-8")
                thumb_html = f'<img src="data:image/jpeg;base64,{b64_data}" style="max-width:140px; max-height:100px; border-radius:4px; border:1px solid #ccc;" alt="Evidence" />'
            else:
                thumb_html = f'<a href="{img_path}" target="_blank">View Image</a>'

        sev_badge = f'<span style="padding:2px 8px; border-radius:12px; font-weight:bold; font-size:12px; background-color: {"#fef2f2" if sev=="high" or sev=="critical" else "#fffbe6"}; color: {"#991b1b" if sev=="high" or sev=="critical" else "#854d0e"}; border: 1px solid {"#fca5a5" if sev=="high" or sev=="critical" else "#fde047"};">{sev.upper()}</span>'

        event_rows_html += f"""
        <tr>
            <td style="padding:10px; border-bottom:1px solid #e5e7eb;">{ts}</td>
            <td style="padding:10px; border-bottom:1px solid #e5e7eb; font-weight:bold;">{ev_type}</td>
            <td style="padding:10px; border-bottom:1px solid #e5e7eb;">{sev_badge}</td>
            <td style="padding:10px; border-bottom:1px solid #e5e7eb;">{detail}</td>
            <td style="padding:10px; border-bottom:1px solid #e5e7eb;">{thumb_html}</td>
        </tr>
        """

    summary_cards_html = ""
    for v_type, count in violation_summary.items():
        summary_cards_html += f"""
        <div style="background:#f8fafc; border:1px solid #e2e8f0; border-radius:6px; padding:12px; text-align:center; min-width:120px;">
            <div style="font-size:20px; font-weight:bold; color:#0f172a;">{count}</div>
            <div style="font-size:12px; color:#64748b; text-transform:uppercase; margin-top:4px;">{v_type}</div>
        </div>
        """

    risk_score = session.get("risk_score", 0.0)
    status = session.get("status", "active")
    status_color = "#16a34a" if status == "completed" else ("#dc2626" if status == "flagged" else "#2563eb")

    score_val = session.get("score")
    percentage_val = session.get("percentage")
    cheating_status = session.get("cheating_status", "clean").upper()
    score_display = f"{percentage_val:.1f}% ({score_val:.0f} pts)" if percentage_val is not None else "Pending / N/A"

    cheating_color = "#dc2626" if cheating_status == "CHEATED" else ("#d97706" if cheating_status == "SUSPICIOUS" else "#16a34a")

    html_content = f"""
    <!DOCTYPE html>
    <html lang="en">
    <head>
        <meta charset="UTF-8">
        <title>ProctorLite Session Report - {session.get('id', '')}</title>
        <style>
            body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; color: #1e293b; background: #fff; margin: 0; padding: 24px; }}
            .container {{ max-width: 900px; margin: 0 auto; }}
            .header {{ display: flex; justify-content: space-between; align-items: center; border-bottom: 2px solid #e2e8f0; padding-bottom: 16px; margin-bottom: 24px; }}
            .title {{ font-size: 24px; font-weight: bold; color: #0f172a; margin: 0; }}
            .badge {{ display: inline-block; padding: 4px 12px; border-radius: 16px; color: #fff; font-weight: bold; background-color: {status_color}; text-transform: uppercase; font-size: 13px; }}
            .grid {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 16px; margin-bottom: 24px; }}
            .card {{ background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; padding: 16px; }}
            .card-title {{ font-size: 12px; color: #64748b; text-transform: uppercase; font-weight: 600; margin-bottom: 6px; }}
            .card-value {{ font-size: 18px; font-weight: bold; color: #0f172a; }}
            table {{ width: 100%; border-collapse: collapse; margin-top: 16px; font-size: 14px; }}
            th {{ background: #f1f5f9; text-align: left; padding: 10px; font-weight: 600; border-bottom: 2px solid #e2e8f0; }}
            .section-title {{ font-size: 18px; font-weight: bold; margin-top: 32px; margin-bottom: 12px; border-bottom: 1px solid #e2e8f0; padding-bottom: 6px; }}
        </style>
    </head>
    <body>
        <div class="container">
            <div class="header">
                <div>
                    <h1 class="title">ProctorLite Session Report</h1>
                    <div style="font-size: 13px; color: #64748b; margin-top: 4px;">Session ID: {session.get('id', '')}</div>
                </div>
                <div style="display: flex; gap: 8px; align-items: center;">
                    <span style="display: inline-block; padding: 4px 12px; border-radius: 16px; color: #fff; font-weight: bold; background-color: {cheating_color}; text-transform: uppercase; font-size: 13px;">{cheating_status}</span>
                    <span class="badge">{status}</span>
                </div>
            </div>

            <div class="grid">
                <div class="card">
                    <div class="card-title">Candidate Name</div>
                    <div class="card-value">{session.get('candidate_name', 'N/A')}</div>
                </div>
                <div class="card">
                    <div class="card-title">Exam Code</div>
                    <div class="card-value">{session.get('exam_code', 'N/A')}</div>
                </div>
                <div class="card">
                    <div class="card-title">Duration</div>
                    <div class="card-value">{duration_str}</div>
                </div>
                <div class="card">
                    <div class="card-title">Academic Exam Score</div>
                    <div class="card-value" style="color: #4f46e5;">{score_display}</div>
                </div>
                <div class="card">
                    <div class="card-title">Suspicion Risk Score</div>
                    <div class="card-value" style="color: {'#dc2626' if risk_score >= 15.0 else '#0f172a'}">{risk_score:.1f}</div>
                </div>
                <div class="card">
                    <div class="card-title">Integrity Status</div>
                    <div class="card-value" style="color: {cheating_color}">{cheating_status}</div>
                </div>
            </div>

            <div class="section-title">Violation Breakdown</div>
            <div style="display: flex; gap: 12px; flex-wrap: wrap;">
                {summary_cards_html if summary_cards_html else '<p style="color:#64748b;">No violations recorded during session.</p>'}
            </div>

            <div class="section-title">Detailed Event Timeline ({len(events)})</div>
            <table>
                <thead>
                    <tr>
                        <th style="width: 180px;">Timestamp</th>
                        <th style="width: 130px;">Event Type</th>
                        <th style="width: 90px;">Severity</th>
                        <th>Details</th>
                        <th style="width: 150px;">Evidence</th>
                    </tr>
                </thead>
                <tbody>
                    {event_rows_html if event_rows_html else '<tr><td colspan="5" style="text-align:center; padding:20px; color:#64748b;">No events recorded.</td></tr>'}
                </tbody>
            </table>
        </div>
    </body>
    </html>
    """
    return html_content

def generate_report_pdf(session: Dict[str, Any], events: List[Dict[str, Any]], base_dir: str = ".") -> Tuple[bytes, str]:
    """
    Attempts to generate PDF report via WeasyPrint or ReportLab.
    Falls back to HTML bytes if PDF generator libraries fail/are missing.
    Returns (bytes_data, media_type)
    """
    html_str = generate_report_html(session, events, base_dir=base_dir)

    # Try WeasyPrint first
    try:
        from weasyprint import HTML
        pdf_bytes = HTML(string=html_str, base_url=base_dir).write_pdf()
        return pdf_bytes, "application/pdf"
    except Exception as e:
        print(f"WeasyPrint PDF generation failed/unavailable: {e}. Trying ReportLab fallback...")

    # Try ReportLab fallback
    try:
        import io
        from reportlab.lib.pagesizes import letter
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.lib import colors

        buffer = io.BytesIO()
        doc = SimpleDocTemplate(buffer, pagesize=letter, rightMargin=36, leftMargin=36, topMargin=36, bottomMargin=36)
        elements = []
        styles = getSampleStyleSheet()

        title_style = ParagraphStyle(
            'DocTitle',
            parent=styles['Heading1'],
            fontSize=20,
            textColor=colors.HexColor('#0f172a'),
            spaceAfter=12
        )
        elements.append(Paragraph(f"ProctorLite Report: {session.get('candidate_name', '')}", title_style))
        elements.append(Paragraph(f"Session ID: {session.get('id', '')} | Exam: {session.get('exam_code', '')} | Risk Score: {session.get('risk_score', 0.0):.1f} | Status: {session.get('status', '').upper()}", styles['Normal']))
        elements.append(Spacer(1, 16))

        # Table data
        table_data = [["Timestamp", "Type", "Severity", "Detail"]]
        for ev in events:
            table_data.append([
                str(ev.get("timestamp", ""))[:19],
                str(ev.get("type", "")),
                str(ev.get("severity", "")).upper(),
                Paragraph(str(ev.get("detail", "")), styles['Normal'])
            ])

        t = Table(table_data, colWidths=[130, 100, 70, 240])
        t.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#f1f5f9')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.HexColor('#0f172a')),
            ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#e2e8f0')),
        ]))
        elements.append(t)
        doc.build(elements)
        buffer.seek(0)
        return buffer.getvalue(), "application/pdf"
    except Exception as e2:
        print(f"ReportLab PDF generation also failed: {e2}. Returning HTML fallback.")
        return html_str.encode("utf-8"), "text/html; charset=utf-8"
