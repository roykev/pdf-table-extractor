#!/usr/bin/env python3
"""
Complete PDF Table Extraction with all methods including Kimi A3B
"""

import os
import sys
import logging
from pdf_table_extractor import PDFTableExtractor, TableDocumentGenerator

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('full_extraction.log'),
        logging.StreamHandler(sys.stdout)
    ]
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

def main():
    logger.info("🚀 Starting Complete PDF Table Extraction")
    logger.info("=" * 60)
    
    # Load API key
    api_key = source_key()
    if not api_key:
        logger.error("❌ OPEN_ROUTER_API_KEY not found in .bashrc")
        return
    
    # PDF path
    pdf_path = "/home/roy/FS/Dropbox/WORK/Nous/basic/seating eur 2025-23-05-25.pdf"
    
    if not os.path.exists(pdf_path):
        logger.error(f"❌ PDF file not found: {pdf_path}")
        return
    
    logger.info(f"📄 Processing PDF: {pdf_path}")
    
    # Initialize extractor with Kimi A3B
    extractor = PDFTableExtractor(pdf_path, api_key=api_key)
    
    # Extract all tables with all methods
    logger.info("🔍 Extracting tables with all methods (pdfplumber, tabula, Kimi A3B)...")
    all_tables = extractor.extract_all_tables(api_key=api_key)
    
    logger.info(f"✅ Extraction completed! Found {len(all_tables)} unique tables")
    
    # Count by method
    methods_count = {}
    borderless_count = 0
    for table in all_tables:
        method = table.get('method', 'unknown')
        methods_count[method] = methods_count.get(method, 0) + 1
        
        # Count borderless tables
        if ('borderless' in str(table.get('table_type', '')) or 
            'borderless' in str(table.get('method', ''))):
            borderless_count += 1
    
    logger.info("📊 Extraction Summary:")
    for method, count in methods_count.items():
        logger.info(f"  - {method}: {count} tables")
    logger.info(f"  - Borderless tables: {borderless_count}")
    
    # Generate reports
    logger.info("📝 Generating reports...")
    
    # Create metadata
    metadata = {
        'title': 'Seating EUR 2025 Complete Table Extraction',
        'author': 'PDF Table Extractor',
        'subject': 'Complete table extraction with Kimi A3B',
        'pages': len(set(table['page'] for table in all_tables)),
        'total_tables': len(all_tables),
        'methods_used': list(set(table.get('method', 'unknown') for table in all_tables))
    }
    
    generator = TableDocumentGenerator(all_tables, metadata)
    
    # Create output directory
    output_dir = "/home/roy/FS/Dropbox/WORK/Nous/basic/output_complete_kimi"
    os.makedirs(output_dir, exist_ok=True)
    
    # Generate all report formats
    base_filename = "seating_eur_2025_complete_extraction"
    
    # PDF Report
    pdf_path = os.path.join(output_dir, f"{base_filename}.pdf")
    generator.generate_pdf_report(pdf_path)
    logger.info(f"✅ PDF report saved: {pdf_path}")
    
    # Excel Report
    excel_path = os.path.join(output_dir, f"{base_filename}.xlsx")
    generator.generate_excel_report(excel_path)
    logger.info(f"✅ Excel report saved: {excel_path}")
    
    # Word Report
    word_path = os.path.join(output_dir, f"{base_filename}.docx")
    generator.generate_word_report(word_path)
    logger.info(f"✅ Word report saved: {word_path}")
    
    logger.info("🎉 Complete extraction finished successfully!")
    logger.info(f"📁 All reports saved in: {output_dir}")

if __name__ == "__main__":
    main() 