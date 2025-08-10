#!/usr/bin/env python3
"""
Generate Side-by-Side Comparison: Original Page vs Extracted Tables
"""

import os
import sys
import logging
import fitz  # PyMuPDF
from PIL import Image
import io
from pdf_table_extractor import PDFTableExtractor, TableDocumentGenerator
from reportlab.lib.pagesizes import A4, landscape
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, PageBreak, Image as RLImage
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.lib import colors

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

def source_key(param="OPEN_ROUTER_API_KEY"):
    """Load API key from .bashrc"""
    bashrc_path = os.path.expanduser("~/.bashrc")
    with open(bashrc_path, "r") as f:
        bashrc_contents = f.read()

    for line in bashrc_contents.split("\n"):
        if not line.strip() or line.strip().startswith("#"):
            continue
        if line.startswith("export "):
            parts = line.split(" ", 1)[1].split("=", 1)
            if len(parts) == 2:
                variable, value = parts
                os.environ[variable] = value.strip('"')
    print(f"Loaded {param}: {os.environ.get(param, 'NOT_FOUND')}")
    return os.environ.get(param)

def convert_page_to_image(pdf_path, page_num, dpi=72):
    """Convert a PDF page to PIL Image"""
    try:
        doc = fitz.open(pdf_path)
        page = doc[page_num - 1]  # 0-indexed
        mat = fitz.Matrix(dpi/72, dpi/72)  # Scale factor
        pix = page.get_pixmap(matrix=mat)
        img_data = pix.tobytes("png")
        img = Image.open(io.BytesIO(img_data))
        doc.close()
        return img
    except Exception as e:
        logger.error(f"Error converting page {page_num} to image: {e}")
        return None

def save_image_to_temp(img, page_num):
    """Save PIL image to temporary file, resizing to fit PDF layout."""
    img = img.copy()
    # Resize to a reasonable size for PDF display
    img.thumbnail((300, 400), Image.LANCZOS)
    temp_path = f"/tmp/page_{page_num}_original_{os.getpid()}.png"
    img.save(temp_path, "PNG")
    return temp_path

def create_side_by_side_comparison(pdf_path, tables_by_page, output_path):
    """Create a side-by-side comparison PDF showing original pages and extracted tables"""
    from reportlab.lib.pagesizes import letter, A4
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, PageBreak, Spacer
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import inch
    from reportlab.lib import colors
    from reportlab.platypus.flowables import Image as RLImage
    
    # Create PDF document
    doc = SimpleDocTemplate(output_path, pagesize=A4)
    story = []
    
    # Define styles
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        'CustomTitle',
        parent=styles['Heading1'],
        fontSize=16,
        spaceAfter=20,
        alignment=1  # Center
    )
    
    # Add title
    story.append(Paragraph("Side-by-Side Comparison: Original Pages vs Extracted Tables", title_style))
    story.append(Spacer(1, 20))
    
    temp_files = []  # Track temp files for cleanup
    
    for page_num in range(1, 6):
        logger.info(f"Processing page {page_num} for comparison...")
        
        # Convert page to image
        img = convert_page_to_image(pdf_path, page_num)
        if img:
            img_path = save_image_to_temp(img, page_num)
            temp_files.append(img_path)
        else:
            img_path = None
        
        # Get tables for this page
        page_tables = tables_by_page.get(page_num, [])
        
        # Create page header
        total_tables = len(page_tables)
        methods_used = list(set(t.get('method', 'unknown') for t in page_tables))
        page_header = f"Page {page_num}: {total_tables} tables found using methods: {', '.join(methods_used)}"
        story.append(Paragraph(page_header, styles['Heading2']))
        story.append(Spacer(1, 10))
        
        # First, show the original page image
        if img_path:
            story.append(Paragraph("Original Page:", styles['Heading3']))
            story.append(RLImage(img_path, width=3*inch, height=4*inch))
            story.append(Spacer(1, 20))
        
        if page_tables:
            story.append(Paragraph("Extracted Tables:", styles['Heading3']))
            story.append(Spacer(1, 10))
            
            # Create detailed table data for extracted tables
            all_tables_data = []
            
            for i, table in enumerate(page_tables):
                df = table['dataframe']
                method = table.get('method', 'unknown')
                table_header = f"Table {i+1} ({method}) - {len(df)} rows × {len(df.columns)} columns"
                all_tables_data.append([table_header])
                
                if len(df) > 0:
                    all_tables_data.append(df.columns.tolist())
                    # Show more rows - let it flow to multiple pages if needed
                    for idx, row in df.head(15).iterrows():  # Show up to 15 rows
                        all_tables_data.append(row.tolist())
                    if len(df) > 15:
                        all_tables_data.append([f"... and {len(df) - 15} more rows"])
                all_tables_data.append([])  # Empty row between tables
            
            # Create the extracted tables table
            if all_tables_data:
                max_cols = max(len(row) for row in all_tables_data if row)
                col_width = min(1.5*inch, 7*inch / max_cols)  # Wider columns
                rl_table = Table(all_tables_data, colWidths=[col_width] * max_cols, repeatRows=1)
                
                # Style the table with better spacing
                table_style = TableStyle([
                    ('BACKGROUND', (0, 0), (-1, 0), colors.grey),
                    ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                    ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                    ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                    ('FONTSIZE', (0, 0), (-1, 0), 12),
                    ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
                    ('BACKGROUND', (0, 1), (-1, -1), colors.beige),
                    ('GRID', (0, 0), (-1, -1), 1, colors.black),
                    ('FONTSIZE', (0, 1), (-1, -1), 10),
                    ('TOPPADDING', (0, 1), (-1, -1), 8),
                    ('BOTTOMPADDING', (0, 1), (-1, -1), 8),
                ])
                rl_table.setStyle(table_style)
                story.append(rl_table)
            else:
                story.append(Paragraph("No tables extracted from this page", styles['Normal']))
        else:
            story.append(Paragraph("No tables extracted from this page", styles['Normal']))
        
        story.append(PageBreak())
    
    # Build the PDF
    doc.build(story)
    
    # Clean up temp files
    for temp_file in temp_files:
        try:
            os.remove(temp_file)
        except:
            pass

def create_html_comparison(pdf_path, tables_by_page, output_path):
    """Create an HTML comparison showing original pages and extracted tables"""
    import base64
    from io import BytesIO
    
    # Convert output path to HTML
    html_path = output_path.replace('.pdf', '.html')
    
    html_content = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>PDF Table Extraction Comparison</title>
    <style>
        body {
            font-family: Arial, sans-serif;
            margin: 20px;
            background-color: #f5f5f5;
        }
        .container {
            max-width: 1400px;
            margin: 0 auto;
            background-color: white;
            padding: 20px;
            border-radius: 8px;
            box-shadow: 0 2px 10px rgba(0,0,0,0.1);
        }
        h1 {
            text-align: center;
            color: #333;
            margin-bottom: 30px;
        }
        .page-section {
            margin-bottom: 40px;
            border: 2px solid #ddd;
            border-radius: 8px;
            overflow: hidden;
        }
        .page-header {
            background-color: #4CAF50;
            color: white;
            padding: 15px;
            font-size: 18px;
            font-weight: bold;
        }
        .page-content {
            display: flex;
            min-height: 400px;
        }
        .original-section {
            flex: 1;
            padding: 20px;
            border-right: 2px solid #ddd;
            background-color: #f9f9f9;
        }
        .tables-section {
            flex: 2;
            padding: 20px;
            background-color: white;
        }
        .original-image {
            max-width: 100%;
            height: auto;
            border: 1px solid #ccc;
            border-radius: 4px;
            cursor: pointer;
            transition: transform 0.2s;
        }
        .original-image:hover {
            transform: scale(1.02);
            box-shadow: 0 4px 10px rgba(0,0,0,0.2);
        }
        .table-container {
            margin-bottom: 20px;
        }
        .table-header {
            background-color: #2196F3;
            color: white;
            padding: 10px;
            border-radius: 4px 4px 0 0;
            font-weight: bold;
        }
        table {
            width: 100%;
            border-collapse: collapse;
            margin-bottom: 10px;
        }
        th, td {
            border: 1px solid #ddd;
            padding: 8px;
            text-align: left;
            font-size: 12px;
        }
        th {
            background-color: #f2f2f2;
            font-weight: bold;
        }
        tr:nth-child(even) {
            background-color: #f9f9f9;
        }
        .no-tables {
            color: #666;
            font-style: italic;
            text-align: center;
            padding: 20px;
        }
        .table-count {
            background-color: #FF9800;
            color: white;
            padding: 5px 10px;
            border-radius: 15px;
            font-size: 12px;
            margin-left: 10px;
        }
        .methods-used {
            color: #666;
            font-size: 14px;
            margin-top: 5px;
        }
        
        /* Modal styles */
        .modal {
            display: none;
            position: fixed;
            z-index: 1000;
            left: 0;
            top: 0;
            width: 100%;
            height: 100%;
            background-color: rgba(0,0,0,0.8);
        }
        .modal-content {
            margin: auto;
            display: block;
            max-width: 90%;
            max-height: 90%;
            margin-top: 5%;
        }
        .close {
            position: absolute;
            top: 15px;
            right: 35px;
            color: #f1f1f1;
            font-size: 40px;
            font-weight: bold;
            cursor: pointer;
        }
        .close:hover {
            color: #bbb;
        }
    </style>
</head>
<body>
    <div class="container">
        <h1>PDF Table Extraction Comparison</h1>
"""
    
    for page_num in range(1, 6):
        logger.info(f"Processing page {page_num} for HTML comparison...")
        
        # Convert page to image and encode as base64
        img = convert_page_to_image(pdf_path, page_num)
        img_base64 = ""
        if img:
            # Convert PIL image to base64
            buffer = BytesIO()
            img.save(buffer, format='PNG')
            img_base64 = base64.b64encode(buffer.getvalue()).decode()
        
        # Get tables for this page
        page_tables = tables_by_page.get(page_num, [])
        total_tables = len(page_tables)
        methods_used = list(set(t.get('method', 'unknown') for t in page_tables))
        
        html_content += f"""
        <div class="page-section">
            <div class="page-header">
                Page {page_num} <span class="table-count">{total_tables} tables</span>
                <div class="methods-used">Methods: {', '.join(methods_used)}</div>
            </div>
            <div class="page-content">
                <div class="original-section">
                    <h3>Original Page</h3>
"""
        
        if img_base64:
            html_content += f'<img src="data:image/png;base64,{img_base64}" class="original-image" alt="Original Page {page_num}">'
        else:
            html_content += '<p class="no-tables">Original page image not available</p>'
        
        html_content += """
                </div>
                <div class="tables-section">
                    <h3>Extracted Tables</h3>
"""
        
        if page_tables:
            for i, table in enumerate(page_tables):
                df = table['dataframe']
                method = table.get('method', 'unknown')
                
                html_content += f"""
                    <div class="table-container">
                        <div class="table-header">
                            Table {i+1} ({method}) - {len(df)} rows × {len(df.columns)} columns
                        </div>
"""
                
                if len(df) > 0:
                    # Create HTML table
                    html_content += '<table>\n<thead>\n<tr>'
                    for col in df.columns:
                        html_content += f'<th>{col}</th>'
                    html_content += '</tr>\n</thead>\n<tbody>'
                    
                    # Show up to 20 rows
                    for idx, row in df.head(20).iterrows():
                        html_content += '<tr>'
                        for val in row:
                            html_content += f'<td>{val}</td>'
                        html_content += '</tr>'
                    
                    if len(df) > 20:
                        html_content += f'<tr><td colspan="{len(df.columns)}" style="text-align: center; font-style: italic;">... and {len(df) - 20} more rows</td></tr>'
                    
                    html_content += '</tbody>\n</table>'
                else:
                    html_content += '<p class="no-tables">Empty table</p>'
                
                html_content += '</div>'
        else:
            html_content += '<p class="no-tables">No tables extracted from this page</p>'
        
        html_content += """
                </div>
            </div>
        </div>
"""
    
    html_content += """
    </div>
    
    <!-- Modal for enlarged images -->
    <div id="imageModal" class="modal">
        <span class="close">&times;</span>
        <img class="modal-content" id="modalImage">
    </div>
    
    <script>
        // Get the modal
        var modal = document.getElementById("imageModal");
        var modalImg = document.getElementById("modalImage");
        var closeBtn = document.getElementsByClassName("close")[0];
        
        // Get all original images and add click event
        var images = document.querySelectorAll('.original-image');
        images.forEach(function(img) {
            img.onclick = function() {
                modal.style.display = "block";
                modalImg.src = this.src;
            }
        });
        
        // Close modal when clicking X
        closeBtn.onclick = function() {
            modal.style.display = "none";
        }
        
        // Close modal when clicking outside
        modal.onclick = function(e) {
            if (e.target === modal) {
                modal.style.display = "none";
            }
        }
        
        // Close modal with Escape key
        document.addEventListener('keydown', function(e) {
            if (e.key === 'Escape') {
                modal.style.display = "none";
            }
        });
    </script>
</body>
</html>
"""
    
    # Write HTML file
    with open(html_path, 'w', encoding='utf-8') as f:
        f.write(html_content)
    
    logger.info(f"✅ HTML comparison generated: {html_path}")
    return html_path

def main():
    """Main function to generate side-by-side comparison"""
    # Setup logging
    logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
    logger = logging.getLogger(__name__)
    
    logger.info("🔄 Starting Side-by-Side Comparison Generation")
    logger.info("=" * 60)
    
    # Load API key
    api_key = source_key()
    if api_key:
        logger.info(f"Loaded OPEN_ROUTER_API_KEY: {api_key[:20]}...")
    else:
        logger.warning("No API key found, Kimi A3B extraction will be skipped")
    
    # PDF path
    pdf_path = "/home/roy/FS/Dropbox/WORK/Nous/basic/seating eur 2025-23-05-25.pdf"
    logger.info(f"📄 Processing PDF: {pdf_path}")
    
    # Extract tables with all methods (only pages 1-5)
    extractor = PDFTableExtractor(pdf_path, api_key=api_key)
    logger.info("🔍 Extracting tables with all methods (pdfplumber, tabula, Kimi A3B)...")
    
    logger.info("📄 Extracting with pdfplumber...")
    pdfplumber_tables = extractor.extract_with_pdfplumber()
    
    logger.info("📄 Extracting with tabula...")
    tabula_tables = extractor.extract_with_tabula()
    
    # Skip Kimi A3B to avoid timeout issues
    kimi_tables = []
    logger.info("📄 Skipping Kimi A3B extraction to avoid timeout...")
    
    all_tables = pdfplumber_tables + tabula_tables + kimi_tables
    
    logger.info(f"✅ Extraction completed! Found {len(all_tables)} total tables")
    logger.info(f"📊 Breakdown: {len(pdfplumber_tables)} pdfplumber, {len(tabula_tables)} tabula, {len(kimi_tables)} Kimi A3B")
    
    # Filter for pages 1-5 only
    pages_1_5_tables = [t for t in all_tables if 1 <= t['page'] <= 5]
    logger.info(f"📊 Pages 1-5: Found {len(pages_1_5_tables)} tables")
    
    # Group tables by page
    tables_by_page = {}
    for table in pages_1_5_tables:
        page_num = table['page']
        if page_num not in tables_by_page:
            tables_by_page[page_num] = []
        tables_by_page[page_num].append(table)
    
    # Create output directory
    output_dir = "/home/roy/FS/Dropbox/WORK/Nous/basic/output_side_by_side"
    os.makedirs(output_dir, exist_ok=True)
    
    # Generate both PDF and HTML comparisons
    comparison_pdf_path = os.path.join(output_dir, "pages_1_5_side_by_side_comparison.pdf")
    comparison_html_path = os.path.join(output_dir, "pages_1_5_side_by_side_comparison.html")
    
    logger.info(f"Creating side-by-side comparisons...")
    
    # Generate PDF version
    try:
        create_side_by_side_comparison(pdf_path, tables_by_page, comparison_pdf_path)
        logger.info(f"✅ PDF comparison generated: {comparison_pdf_path}")
    except Exception as e:
        logger.warning(f"⚠️ PDF generation failed: {e}")
    
    # Generate HTML version
    try:
        create_html_comparison(pdf_path, tables_by_page, comparison_html_path)
        logger.info(f"✅ HTML comparison generated: {comparison_html_path}")
    except Exception as e:
        logger.warning(f"⚠️ HTML generation failed: {e}")
    
    logger.info("🎉 Process completed successfully!")

if __name__ == "__main__":
    main() 